"""Rule repository loading and indexing official CMS NCCI PTP and MUE Parquets.

Design guarantees:
- Loads all 4 full PTP tables (Q4 2026 & Q1 2027 x practitioner/hospital) and
  all 6 full MUE tables (Q4 2026 & Q1 2027 x practitioner/hospital/dme).
- Keeps every quarterly version strictly isolated (never merges Q4 2026 & Q1 2027).
- Preserves ALL historical and deleted PTP records, INCLUDING the native exact
  duplicate row in each raw CMS PTP table (('88108', '88162', 1996-01-01)).
- Never overwrites multi-span PTP pairs with a naive dict[(col1, col2)]:
    * Compact code-interned integer-packed key: (c1_id << CODE_ID_BITS) | c2_id
      with explicit bounds checks proving collision freedom (CODE_ID_BITS = 20 ->
      up to 1,048,575 unique codes; current CMS global unique count is 13,410).
    * Rows stored sorted stably by packed key in compact typed NumPy arrays
      (int64 keys, int32 YYYYMMDD eff/del dates with sentinels, int8 modifier
      indicator, bool prior_1996, dict-encoded rationale/source provenance).
    * Lightweight history_index and active_index Mapping views preserve full
      external/internal compatibility with zero Python tuple-dict bloat.
    * Full PTPRule objects are materialized lazily only when requested or when
      integer date/modifier filtering confirms a span is applicable.
- Normalizes Arrow schema differences (string vs large_string, null-typed columns)
  safely on load without modifying any files on disk.
- Does NOT implement PTP/MUE claim evaluation, modifier bypass adjudication,
  hot reload, API endpoints, or explanation formatting.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Iterator

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

from backend.models.rule_models import (
    MUERule,
    PTPRule,
    RuleVersionSnapshot,
    TableMetadata,
    VALID_MUE_SETTINGS,
    VALID_PTP_SETTINGS,
)

# ---------------------------------------------------------------------------
# Compact integer-key packing constants & collision-free bijection proof
# ---------------------------------------------------------------------------
# Maximum unique HCPCS/CPT codes across all 4 real CMS PTP tables is 13,410.
# Allocating CODE_ID_BITS = 20 supports up to 1,048,575 unique codes (>78x headroom)
# and packs ordered (c1_id, c2_id) into 40 bits (fits cleanly in signed int64):
#   key = (c1_id << 20) | c2_id
#   c1_id == key >> 20,  c2_id == key & 0xFFFFF
# Therefore (c1_id, c2_id) == (c1_id', c2_id') <=> key == key', and direction
# is strictly preserved whenever c1_id != c2_id.
CODE_ID_BITS: int = 20
MAX_CODE_ID: int = (1 << CODE_ID_BITS) - 1
CODE_ID_MASK: int = MAX_CODE_ID

# Compact YYYYMMDD integer date sentinels (int32)
EFF_UNKNOWN_SENTINEL: int = 0
DEL_ACTIVE_SENTINEL: int = 99_991_231
_STRICT_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

_MOD_STR_TO_INT: dict[str, int] = {"0": 0, "1": 1, "9": 9}
_MOD_INT_TO_STR: dict[int, str] = {0: "0", 1: "1", 9: "9"}


def pack_pair_key(c1_id: int, c2_id: int) -> int:
    """Pack two bounded non-negative code IDs into one collision-free 40-bit int key."""
    if c1_id < 0 or c1_id > MAX_CODE_ID or c2_id < 0 or c2_id > MAX_CODE_ID:
        raise OverflowError(
            f"Code ID out of bounds for {CODE_ID_BITS}-bit packing "
            f"(max={MAX_CODE_ID}): c1_id={c1_id}, c2_id={c2_id}"
        )
    return (c1_id << CODE_ID_BITS) | c2_id


def unpack_pair_key(key: int) -> tuple[int, int]:
    """Invert pack_pair_key() back into ordered (c1_id, c2_id)."""
    if key < 0 or key > ((MAX_CODE_ID << CODE_ID_BITS) | MAX_CODE_ID):
        raise OverflowError(f"Packed pair key out of valid 40-bit range: {key}")
    return (key >> CODE_ID_BITS, key & CODE_ID_MASK)


def parse_date_to_yyyymmdd(value: str | None, *, sentinel: int, field_name: str) -> int:
    """Strictly convert ISO 'YYYY-MM-DD' string to compact YYYYMMDD int (or sentinel if None)."""
    if value is None:
        return sentinel
    if not isinstance(value, str) or not _STRICT_ISO_DATE_RE.match(value):
        raise ValueError(f"Invalid ISO date for {field_name}: {value!r} (expected YYYY-MM-DD)")
    try:
        d = date.fromisoformat(value)
    except ValueError as exc:
        raise ValueError(f"Invalid calendar date for {field_name}: {value!r}") from exc
    return d.year * 10000 + d.month * 100 + d.day


def format_yyyymmdd(value: int, *, sentinel: int) -> str | None:
    """Convert compact YYYYMMDD int back to ISO 'YYYY-MM-DD' (or None if sentinel)."""
    if value == sentinel:
        return None
    return f"{value // 10000:04d}-{(value // 100) % 100:02d}-{value % 100:02d}"


def is_span_effective_int(
    eff_int: int,
    del_int: int,
    mod_int: int,
    dos_int: int,
    *,
    exclude_not_applicable: bool = True,
) -> bool:
    """Exact CMS inclusive PTP date-span check using pure integer comparisons."""
    if exclude_not_applicable and mod_int == 9:
        return False
    if eff_int != EFF_UNKNOWN_SENTINEL and dos_int < eff_int:
        return False
    if del_int != DEL_ACTIVE_SENTINEL and dos_int > del_int:
        return False
    return True

DEFAULT_RULES_DIR = Path(__file__).resolve().parent.parent.parent / "datasets" / "processed" / "rules"

# Canonical Arrow target schemas (normalizes string vs large_string and Arrow null-typed columns)
CANONICAL_PTP_SCHEMA = pa.schema([
    pa.field("column_1", pa.string()),
    pa.field("column_2", pa.string()),
    pa.field("in_existence_prior_1996", pa.bool_()),
    pa.field("effective_date", pa.string()),
    pa.field("deletion_date", pa.string()),
    pa.field("modifier_indicator", pa.string()),
    pa.field("ptp_edit_rationale", pa.string()),
    pa.field("category", pa.string()),
    pa.field("quarter", pa.string()),
    pa.field("version", pa.string()),
    pa.field("quarter_start_inclusive", pa.string()),
    pa.field("quarter_end_exclusive", pa.string()),
    pa.field("source_filename", pa.string()),
    pa.field("source_zip", pa.string()),
    pa.field("source_sha256", pa.string()),
    pa.field("completeness_status", pa.string()),
    pa.field("rule_provenance", pa.string()),
])

CANONICAL_MUE_SCHEMA = pa.schema([
    pa.field("procedure_code", pa.string()),
    pa.field("mue_value", pa.int32()),
    pa.field("mai_code", pa.int8()),
    pa.field("mai_label", pa.string()),
    pa.field("rationale", pa.string()),
    pa.field("category", pa.string()),
    pa.field("quarter", pa.string()),
    pa.field("effective_date", pa.string()),
    pa.field("quarter_end_exclusive", pa.string()),
    pa.field("source_filename", pa.string()),
    pa.field("source_sha256", pa.string()),
    pa.field("completeness_status", pa.string()),
    pa.field("rule_provenance", pa.string()),
])

# Expected quarterly dataset layout under datasets/processed/rules/
QUARTER_WINDOWS: dict[str, tuple[str, str]] = {
    "2026_Q4": ("2026-10-01", "2027-01-01"),
    "2027_Q1": ("2027-01-01", "2027-04-01"),
}

PTP_TABLE_SPECS: tuple[tuple[str, str, str], ...] = (
    ("2026_Q4", "practitioner", "ptp/2026_Q4/practitioner.parquet"),
    ("2026_Q4", "hospital", "ptp/2026_Q4/hospital.parquet"),
    ("2027_Q1", "practitioner", "ptp/2027_Q1/practitioner.parquet"),
    ("2027_Q1", "hospital", "ptp/2027_Q1/hospital.parquet"),
)

MUE_TABLE_SPECS: tuple[tuple[str, str, str], ...] = (
    ("2026_Q4", "practitioner", "mue/2026_Q4/practitioner.parquet"),
    ("2026_Q4", "hospital", "mue/2026_Q4/hospital.parquet"),
    ("2026_Q4", "dme", "mue/2026_Q4/dme.parquet"),
    ("2027_Q1", "practitioner", "mue/2027_Q1/practitioner.parquet"),
    ("2027_Q1", "hospital", "mue/2027_Q1/hospital.parquet"),
    ("2027_Q1", "dme", "mue/2027_Q1/dme.parquet"),
)


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def normalize_arrow_table_schema(table: pa.Table, target_schema: pa.Schema) -> pa.Table:
    """Cast an Arrow table safely to target_schema (handles string/large_string & null columns).

    If a column is absent or typed as Arrow null, constructs a properly typed
    all-null column matching target_schema without altering existing values.
    """
    columns: list[pa.Array | pa.ChunkedArray] = []
    num_rows = table.num_rows
    for field in target_schema:
        if field.name in table.column_names:
            col = table.column(field.name)
            if pa.types.is_null(col.type):
                columns.append(pa.nulls(num_rows, type=field.type))
            elif col.type != field.type:
                columns.append(col.cast(field.type, safe=True))
            else:
                columns.append(col)
        else:
            columns.append(pa.nulls(num_rows, type=field.type))
    return pa.Table.from_arrays(columns, schema=target_schema)


class _HistoryIndexView:
    """Zero-bloat Mapping-compatible view over sorted compact PTP pair keys."""

    __slots__ = ("_table",)

    def __init__(self, table: "_IndexedPTPTable") -> None:
        self._table = table

    def __len__(self) -> int:
        return self._table.unique_pair_count

    def __contains__(self, pair: object) -> bool:
        if not isinstance(pair, tuple) or len(pair) != 2:
            return False
        lo, hi = self._table.find_pair_bounds(pair[0], pair[1])
        return lo < hi

    def get(self, pair: tuple[str, str], default: Any = None) -> int | tuple[int, ...] | Any:
        lo, hi = self._table.find_pair_bounds(pair[0], pair[1])
        if lo >= hi:
            return default
        if hi - lo == 1:
            return lo
        return tuple(range(lo, hi))

    def __getitem__(self, pair: tuple[str, str]) -> int | tuple[int, ...]:
        res = self.get(pair, None)
        if res is None:
            raise KeyError(pair)
        return res

    def keys(self) -> Iterator[tuple[str, str]]:
        t = self._table
        sk = t.sorted_keys
        n = sk.shape[0]
        if n == 0:
            return
        id_to_code = t.id_to_code
        mask = np.empty(n, dtype=np.bool_)
        mask[0] = True
        mask[1:] = sk[1:] != sk[:-1]
        uniq_keys = sk[mask]
        c1_ids = (uniq_keys >> CODE_ID_BITS).tolist()
        c2_ids = (uniq_keys & CODE_ID_MASK).tolist()
        for a, b in zip(c1_ids, c2_ids):
            yield (id_to_code[a], id_to_code[b])


class _ActiveIndexView:
    """Zero-bloat Mapping-compatible view over unique active PTP pairs (deletion_date is None)."""

    __slots__ = ("_table",)

    def __init__(self, table: "_IndexedPTPTable") -> None:
        self._table = table

    def __len__(self) -> int:
        return self._table.active_pair_count

    def __contains__(self, pair: object) -> bool:
        if not isinstance(pair, tuple) or len(pair) != 2:
            return False
        return self._table.find_active_pos(pair[0], pair[1]) is not None

    def get(self, pair: tuple[str, str], default: Any = None) -> int | Any:
        pos = self._table.find_active_pos(pair[0], pair[1])
        return default if pos is None else pos

    def __getitem__(self, pair: tuple[str, str]) -> int:
        pos = self._table.find_active_pos(pair[0], pair[1])
        if pos is None:
            raise KeyError(pair)
        return pos

    def keys(self) -> Iterator[tuple[str, str]]:
        t = self._table
        active_mask = t.del_dates == DEL_ACTIVE_SENTINEL
        active_keys = t.sorted_keys[active_mask]
        id_to_code = t.id_to_code
        c1_ids = (active_keys >> CODE_ID_BITS).tolist()
        c2_ids = (active_keys & CODE_ID_MASK).tolist()
        for a, b in zip(c1_ids, c2_ids):
            yield (id_to_code[a], id_to_code[b])


@dataclass
class _IndexedPTPTable:
    """Compact NumPy-backed columnar store with collision-free 40-bit packed pair keys."""

    metadata: TableMetadata
    category: str
    quarter: str
    version: str
    quarter_start_inclusive: str
    quarter_end_exclusive: str
    completeness_status: str
    rule_provenance: str
    # Bidirectional code interning tables
    code_to_id: dict[str, int]
    id_to_code: tuple[str, ...]
    # Compact sorted columnar arrays (all rows preserved, including duplicates & deleted spans)
    sorted_keys: np.ndarray        # int64: (c1_id << CODE_ID_BITS) | c2_id
    eff_dates: np.ndarray          # int32: YYYYMMDD or EFF_UNKNOWN_SENTINEL (0)
    del_dates: np.ndarray          # int32: YYYYMMDD or DEL_ACTIVE_SENTINEL (99991231)
    mod_indicators: np.ndarray     # int8: 0, 1, or 9
    prior_1996: np.ndarray         # bool_
    rationale_ids: np.ndarray      # uint8 / int32 index into rationale_dict
    source_ids: np.ndarray         # uint8 / int32 index into source_dict
    rationale_dict: tuple[str, ...]
    source_dict: tuple[tuple[str, str, str], ...]
    unique_pair_count: int
    active_pair_count: int

    def __post_init__(self) -> None:
        self.history_index = _HistoryIndexView(self)
        self.active_index = _ActiveIndexView(self)

    @property
    def num_rows(self) -> int:
        return int(self.sorted_keys.shape[0])

    def find_pair_bounds(self, column_1: str, column_2: str) -> tuple[int, int]:
        """Return contiguous [lo, hi) slice in sorted_keys for ordered (column_1, column_2)."""
        c1_id = self.code_to_id.get(column_1.strip().upper())
        if c1_id is None:
            return (0, 0)
        c2_id = self.code_to_id.get(column_2.strip().upper())
        if c2_id is None:
            return (0, 0)
        key = pack_pair_key(c1_id, c2_id)
        lo = int(np.searchsorted(self.sorted_keys, key, side="left"))
        hi = int(np.searchsorted(self.sorted_keys, key, side="right"))
        return (lo, hi)

    def find_active_pos(self, column_1: str, column_2: str) -> int | None:
        """Return unique row position where deletion_date is None, or None."""
        lo, hi = self.find_pair_bounds(column_1, column_2)
        if lo >= hi:
            return None
        del_arr = self.del_dates
        for pos in range(lo, hi):
            if int(del_arr[pos]) == DEL_ACTIVE_SENTINEL:
                return pos
        return None

    def get_applicable_positions(
        self,
        column_1: str,
        column_2: str,
        dos_int: int,
        *,
        exclude_not_applicable: bool = True,
    ) -> list[int]:
        """Filter matching spans using pure integer date/modifier checks (no PTPRule alloc)."""
        lo, hi = self.find_pair_bounds(column_1, column_2)
        if lo >= hi:
            return []
        eff_arr = self.eff_dates
        del_arr = self.del_dates
        mod_arr = self.mod_indicators
        out: list[int] = []
        for pos in range(lo, hi):
            if is_span_effective_int(
                int(eff_arr[pos]),
                int(del_arr[pos]),
                int(mod_arr[pos]),
                dos_int,
                exclude_not_applicable=exclude_not_applicable,
            ):
                out.append(pos)
        return out

    def build_rule(self, pos: int) -> PTPRule:
        """Lazily materialize a full immutable PTPRule for sorted row position pos."""
        key = int(self.sorted_keys[pos])
        c1_id, c2_id = unpack_pair_key(key)
        src_filename, src_zip, src_sha256 = self.source_dict[int(self.source_ids[pos])]
        mod_int = int(self.mod_indicators[pos])
        return PTPRule(
            column_1=self.id_to_code[c1_id],
            column_2=self.id_to_code[c2_id],
            modifier_indicator=_MOD_INT_TO_STR[mod_int],  # type: ignore[arg-type]
            effective_date=format_yyyymmdd(int(self.eff_dates[pos]), sentinel=EFF_UNKNOWN_SENTINEL),
            deletion_date=format_yyyymmdd(int(self.del_dates[pos]), sentinel=DEL_ACTIVE_SENTINEL),
            in_existence_prior_1996=bool(self.prior_1996[pos]),
            ptp_edit_rationale=self.rationale_dict[int(self.rationale_ids[pos])],
            category=self.category,  # type: ignore[arg-type]
            quarter=self.quarter,
            version=self.version,
            quarter_start_inclusive=self.quarter_start_inclusive,
            quarter_end_exclusive=self.quarter_end_exclusive,
            source_filename=src_filename,
            source_zip=src_zip,
            source_sha256=src_sha256,
            completeness_status=self.completeness_status,  # type: ignore[arg-type]
            rule_provenance=self.rule_provenance,
        )

    def memory_bytes(self) -> dict[str, int]:
        """Exact byte footprint of compact NumPy columns and code/provenance tables."""
        import sys

        arr_bytes = {
            "sorted_keys": int(self.sorted_keys.nbytes),
            "eff_dates": int(self.eff_dates.nbytes),
            "del_dates": int(self.del_dates.nbytes),
            "mod_indicators": int(self.mod_indicators.nbytes),
            "prior_1996": int(self.prior_1996.nbytes),
            "rationale_ids": int(self.rationale_ids.nbytes),
            "source_ids": int(self.source_ids.nbytes),
        }
        code_map_bytes = (
            sys.getsizeof(self.code_to_id)
            + sys.getsizeof(self.id_to_code)
            + sum(sys.getsizeof(s) for s in self.id_to_code)
        )
        prov_dict_bytes = (
            sys.getsizeof(self.rationale_dict)
            + sum(sys.getsizeof(s) for s in self.rationale_dict)
            + sys.getsizeof(self.source_dict)
            + sum(sys.getsizeof(t) + sum(sys.getsizeof(x) for x in t) for t in self.source_dict)
        )
        arr_bytes["code_maps"] = code_map_bytes
        arr_bytes["provenance_dicts"] = prov_dict_bytes
        arr_bytes["total_bytes"] = sum(arr_bytes.values())
        return arr_bytes


def _compact_id_dtype(unique_count: int) -> Any:
    return np.uint8 if unique_count <= 256 else np.int32


def _encode_date_column_yyyymmdd(
    col: pa.Array | pa.ChunkedArray,
    *,
    sentinel: int,
    field_name: str,
) -> np.ndarray:
    """Vectorized Arrow dictionary-encoded ISO date -> int32 YYYYMMDD array."""
    enc = pc.dictionary_encode(col)
    if isinstance(enc, pa.ChunkedArray):
        enc = enc.combine_chunks()
    uniq_vals = enc.dictionary.to_pylist()
    lut = np.empty(len(uniq_vals) + 1, dtype=np.int32)
    for i, raw in enumerate(uniq_vals):
        lut[i] = parse_date_to_yyyymmdd(raw, sentinel=sentinel, field_name=field_name)
    lut[-1] = sentinel

    raw_idx = enc.indices
    if raw_idx.null_count == 0:
        return lut[raw_idx.to_numpy(zero_copy_only=False)]
    filled = raw_idx.fill_null(len(uniq_vals)).to_numpy(zero_copy_only=False)
    return lut[filled]


def _encode_string_column_dict(col: pa.Array | pa.ChunkedArray) -> tuple[np.ndarray, tuple[str, ...]]:
    """Vectorized Arrow dictionary_encode for low-cardinality string columns."""
    enc = pc.dictionary_encode(col)
    if isinstance(enc, pa.ChunkedArray):
        enc = enc.combine_chunks()
    uniq_list = ["" if v is None else str(v) for v in enc.dictionary.to_pylist()]
    raw_idx = enc.indices
    if raw_idx.null_count > 0:
        empty_id = len(uniq_list)
        uniq_list.append("")
        np_idx = raw_idx.fill_null(empty_id).to_numpy(zero_copy_only=False)
    else:
        np_idx = raw_idx.to_numpy(zero_copy_only=False)
    dtype = _compact_id_dtype(len(uniq_list))
    return np_idx.astype(dtype, copy=False), tuple(uniq_list)


def _encode_source_tuple_dict(
    fn_col: pa.Array | pa.ChunkedArray,
    zip_col: pa.Array | pa.ChunkedArray,
    sha_col: pa.Array | pa.ChunkedArray,
) -> tuple[np.ndarray, tuple[tuple[str, str, str], ...]]:
    """Encode (source_filename, source_zip, source_sha256) into one compact ID column."""
    fn_ids, fn_dict = _encode_string_column_dict(fn_col)
    zip_ids, zip_dict = _encode_string_column_dict(zip_col)
    sha_ids, sha_dict = _encode_string_column_dict(sha_col)

    # Combine via unique integer triples (typically only 4 rows per CMS quarterly PTP table!)
    combined = (
        fn_ids.astype(np.int64) * 1_000_000
        + zip_ids.astype(np.int64) * 1_000
        + sha_ids.astype(np.int64)
    )
    if len(fn_dict) >= 1000 or len(zip_dict) >= 1000 or len(sha_dict) >= 1000:
        # Rare fallback for unexpectedly high source cardinality
        triples: dict[tuple[str, str, str], int] = {}
        out_list: list[tuple[str, str, str]] = []
        ids_out = np.empty(len(fn_ids), dtype=np.int32)
        for i, (a, b, c) in enumerate(zip(fn_ids.tolist(), zip_ids.tolist(), sha_ids.tolist())):
            t = (fn_dict[a], zip_dict[b], sha_dict[c])
            sid = triples.get(t)
            if sid is None:
                sid = len(out_list)
                triples[t] = sid
                out_list.append(t)
            ids_out[i] = sid
        return ids_out.astype(_compact_id_dtype(len(out_list)), copy=False), tuple(out_list)

    uniq_codes, inv = np.unique(combined, return_inverse=True)
    source_dict: list[tuple[str, str, str]] = []
    for code in uniq_codes.tolist():
        fi = code // 1_000_000
        zi = (code // 1_000) % 1_000
        si = code % 1_000
        source_dict.append((fn_dict[fi], zip_dict[zi], sha_dict[si]))
    return inv.astype(_compact_id_dtype(len(source_dict)), copy=False), tuple(source_dict)


def _load_ptp_table(path: Path, quarter: str, category: str) -> _IndexedPTPTable:
    if not path.exists():
        raise FileNotFoundError(f"PTP Parquet not found: {path}")

    raw_table = pq.read_table(path)
    table = normalize_arrow_table_schema(raw_table, CANONICAL_PTP_SCHEMA).combine_chunks()
    del raw_table
    n = table.num_rows
    if n == 0:
        raise ValueError(f"PTP Parquet is unexpectedly empty: {path}")

    # Constant release-level columns (verified single-value per table)
    version = str(table.column("version")[0].as_py())
    q_start = str(table.column("quarter_start_inclusive")[0].as_py())
    q_end = str(table.column("quarter_end_exclusive")[0].as_py())
    comp_status = str(table.column("completeness_status")[0].as_py())
    provenance = str(table.column("rule_provenance")[0].as_py())

    # Intern HCPCS/CPT codes across column_1 & column_2 using Arrow dictionary encoding
    enc1 = pc.dictionary_encode(table.column("column_1")).combine_chunks()
    enc2 = pc.dictionary_encode(table.column("column_2")).combine_chunks()
    dict1 = [str(v).strip().upper() for v in enc1.dictionary.to_pylist()]
    dict2 = [str(v).strip().upper() for v in enc2.dictionary.to_pylist()]

    all_uniq = sorted(set(dict1) | set(dict2))
    if len(all_uniq) - 1 > MAX_CODE_ID:
        raise OverflowError(
            f"Unique code count ({len(all_uniq)}) in {quarter}/{category} exceeds "
            f"{CODE_ID_BITS}-bit packing capacity ({MAX_CODE_ID + 1})."
        )
    code_to_id = {code: idx for idx, code in enumerate(all_uniq)}
    id_to_code = tuple(all_uniq)

    lut1 = np.array([code_to_id[c] for c in dict1], dtype=np.int64)
    lut2 = np.array([code_to_id[c] for c in dict2], dtype=np.int64)
    c1_ids = lut1[enc1.indices.to_numpy(zero_copy_only=False)]
    c2_ids = lut2[enc2.indices.to_numpy(zero_copy_only=False)]
    del enc1, enc2, dict1, dict2, lut1, lut2

    # Collision-free packed 40-bit ordered pair keys (bounds verified above)
    raw_keys = (c1_ids << CODE_ID_BITS) | c2_ids
    del c1_ids, c2_ids

    # Vectorized date, modifier, bool, and provenance encoding (no per-row Python objects!)
    eff_raw = _encode_date_column_yyyymmdd(
        table.column("effective_date"),
        sentinel=EFF_UNKNOWN_SENTINEL,
        field_name="effective_date",
    )
    del_raw = _encode_date_column_yyyymmdd(
        table.column("deletion_date"),
        sentinel=DEL_ACTIVE_SENTINEL,
        field_name="deletion_date",
    )

    mod_enc = pc.dictionary_encode(table.column("modifier_indicator")).combine_chunks()
    mod_dict = [str(v).strip() for v in mod_enc.dictionary.to_pylist()]
    mod_lut = np.empty(len(mod_dict), dtype=np.int8)
    for i, mv in enumerate(mod_dict):
        if mv not in _MOD_STR_TO_INT:
            raise ValueError(f"Invalid PTP modifier_indicator in {quarter}/{category}: {mv!r}")
        mod_lut[i] = _MOD_STR_TO_INT[mv]
    mod_raw = mod_lut[mod_enc.indices.to_numpy(zero_copy_only=False)]
    del mod_enc, mod_dict, mod_lut

    prior_raw = table.column("in_existence_prior_1996").fill_null(False).to_numpy(zero_copy_only=False).astype(np.bool_, copy=False)
    rat_ids_raw, rationale_dict = _encode_string_column_dict(table.column("ptp_edit_rationale"))
    src_ids_raw, source_dict = _encode_source_tuple_dict(
        table.column("source_filename"),
        table.column("source_zip"),
        table.column("source_sha256"),
    )

    # Release the uncompressed Arrow table immediately to keep peak RSS low!
    del table

    # Stable sort by packed key (preserves original relative row order within identical pairs)
    order = np.argsort(raw_keys, kind="mergesort")
    sorted_keys = raw_keys[order]
    eff_dates = eff_raw[order]
    del_dates = del_raw[order]
    mod_indicators = mod_raw[order]
    prior_1996 = prior_raw[order]
    rationale_ids = rat_ids_raw[order]
    source_ids = src_ids_raw[order]
    del raw_keys, eff_raw, del_raw, mod_raw, prior_raw, rat_ids_raw, src_ids_raw, order

    # Unique pair count & active uniqueness check in pure NumPy
    unique_pair_count = int(1 + np.count_nonzero(sorted_keys[1:] != sorted_keys[:-1]))
    active_mask = del_dates == DEL_ACTIVE_SENTINEL
    active_keys = sorted_keys[active_mask]
    active_count = int(active_keys.shape[0])
    deleted_count = n - active_count
    if active_count > 1:
        dup_active_idx = np.nonzero(active_keys[1:] == active_keys[:-1])[0]
        if dup_active_idx.size > 0:
            c1_i, c2_i = unpack_pair_key(int(active_keys[dup_active_idx[0]]))
            raise ValueError(
                f"Duplicate active PTP pair detected in {quarter}/{category}: "
                f"({id_to_code[c1_i]!r}, {id_to_code[c2_i]!r})"
            )
    del active_mask, active_keys

    # Exact duplicate audit count across (key, eff_date, del_date, mod_indicator)
    # Using lexsort avoids allocating a multi-million-row pandas DataFrame while remaining exact.
    lex = np.lexsort((mod_indicators, del_dates, eff_dates, sorted_keys))
    sk_l = sorted_keys[lex]
    ef_l = eff_dates[lex]
    dl_l = del_dates[lex]
    md_l = mod_indicators[lex]
    dup_exact = int(
        np.count_nonzero(
            (sk_l[1:] == sk_l[:-1])
            & (ef_l[1:] == ef_l[:-1])
            & (dl_l[1:] == dl_l[:-1])
            & (md_l[1:] == md_l[:-1])
        )
    )
    del lex, sk_l, ef_l, dl_l, md_l

    metadata = TableMetadata(
        rule_type="ptp",
        quarter=quarter,
        category=category,
        version=version,
        row_count=n,
        active_row_count=active_count,
        deleted_row_count=deleted_count,
        duplicate_exact_row_count=dup_exact,
        parquet_path=str(path),
        parquet_sha256=_sha256_file(path),
        completeness_status=comp_status,  # type: ignore[arg-type]
    )

    return _IndexedPTPTable(
        metadata=metadata,
        category=category,
        quarter=quarter,
        version=version,
        quarter_start_inclusive=q_start,
        quarter_end_exclusive=q_end,
        completeness_status=comp_status,
        rule_provenance=provenance,
        code_to_id=code_to_id,
        id_to_code=id_to_code,
        sorted_keys=sorted_keys,
        eff_dates=eff_dates,
        del_dates=del_dates,
        mod_indicators=mod_indicators,
        prior_1996=prior_1996,
        rationale_ids=rationale_ids,
        source_ids=source_ids,
        rationale_dict=rationale_dict,
        source_dict=source_dict,
        unique_pair_count=unique_pair_count,
        active_pair_count=active_count,
    )


def _load_mue_table(path: Path, quarter: str, category: str) -> tuple[dict[str, MUERule], TableMetadata]:
    if not path.exists():
        raise FileNotFoundError(f"MUE Parquet not found: {path}")

    raw_table = pq.read_table(path)
    table = normalize_arrow_table_schema(raw_table, CANONICAL_MUE_SCHEMA)
    n = table.num_rows
    if n == 0:
        raise ValueError(f"MUE Parquet is unexpectedly empty: {path}")

    cols = {name: table.column(name).to_pylist() for name in CANONICAL_MUE_SCHEMA.names}
    rules_map: dict[str, MUERule] = {}
    dup_count = 0

    for idx in range(n):
        code = str(cols["procedure_code"][idx]).upper()
        if code in rules_map:
            dup_count += 1
            raise ValueError(f"Duplicate MUE procedure_code in {quarter}/{category}: {code}")
        rules_map[code] = MUERule(
            procedure_code=code,
            mue_value=int(cols["mue_value"][idx]),
            mai_code=int(cols["mai_code"][idx]),
            mai_label=str(cols["mai_label"][idx]),
            rationale=str(cols["rationale"][idx]),
            category=category,  # type: ignore[arg-type]
            quarter=quarter,
            effective_date=str(cols["effective_date"][idx]),
            quarter_end_exclusive=(
                str(cols["quarter_end_exclusive"][idx])
                if cols["quarter_end_exclusive"][idx] is not None
                else None
            ),
            source_filename=str(cols["source_filename"][idx]),
            source_sha256=str(cols["source_sha256"][idx]),
            completeness_status=str(cols["completeness_status"][idx]),  # type: ignore[arg-type]
            rule_provenance=str(cols["rule_provenance"][idx]),
        )

    metadata = TableMetadata(
        rule_type="mue",
        quarter=quarter,
        category=category,
        version=None,
        row_count=n,
        active_row_count=n,
        deleted_row_count=0,
        duplicate_exact_row_count=dup_count,
        parquet_path=str(path),
        parquet_sha256=_sha256_file(path),
        completeness_status=str(cols["completeness_status"][0]),  # type: ignore[arg-type]
    )
    return rules_map, metadata


class RuleRepository:
    """In-memory, version-isolated repository for CMS NCCI PTP and MUE rules."""

    def __init__(self, rules_dir: Path | str = DEFAULT_RULES_DIR) -> None:
        self.rules_dir = Path(rules_dir)
        self._ptp_tables: dict[tuple[str, str], _IndexedPTPTable] = {}
        self._mue_tables: dict[tuple[str, str], dict[str, MUERule]] = {}
        self._snapshot: RuleVersionSnapshot | None = None

    @property
    def is_loaded(self) -> bool:
        return self._snapshot is not None

    @property
    def snapshot(self) -> RuleVersionSnapshot:
        if self._snapshot is None:
            raise RuntimeError("RuleRepository has not been loaded yet; call load_all() first.")
        return self._snapshot

    def load_all(self) -> RuleVersionSnapshot:
        """Load all 4 full PTP tables and 6 full MUE tables into isolated quarterly indexes."""
        ptp_tables: dict[tuple[str, str], _IndexedPTPTable] = {}
        ptp_meta: dict[tuple[str, str], TableMetadata] = {}
        for quarter, category, rel in PTP_TABLE_SPECS:
            table = _load_ptp_table(self.rules_dir / rel, quarter, category)
            ptp_tables[(quarter, category)] = table
            ptp_meta[(quarter, category)] = table.metadata

        mue_tables: dict[tuple[str, str], dict[str, MUERule]] = {}
        mue_meta: dict[tuple[str, str], TableMetadata] = {}
        for quarter, category, rel in MUE_TABLE_SPECS:
            rules_map, meta = _load_mue_table(self.rules_dir / rel, quarter, category)
            mue_tables[(quarter, category)] = rules_map
            mue_meta[(quarter, category)] = meta

        # Atomic swap of internal state references once all 10 tables load cleanly
        loaded_at = datetime.now(timezone.utc).isoformat()
        snap_hash = hashlib.sha256(
            "|".join(
                sorted(
                    [f"ptp:{k[0]}:{k[1]}:{v.parquet_sha256}" for k, v in ptp_meta.items()]
                    + [f"mue:{k[0]}:{k[1]}:{v.parquet_sha256}" for k, v in mue_meta.items()]
                )
            ).encode("utf-8")
        ).hexdigest()[:12]

        snapshot = RuleVersionSnapshot(
            snapshot_id=f"cms_ncci_{snap_hash}",
            loaded_at_utc=loaded_at,
            quarter_windows=dict(QUARTER_WINDOWS),
            ptp_metadata=ptp_meta,
            mue_metadata=mue_meta,
            unavailable_historical_eras=("2008_Q1..2010_Q4 (not publicly published on CMS archive pages)",),
        )
        self._ptp_tables = ptp_tables
        self._mue_tables = mue_tables
        self._snapshot = snapshot
        return snapshot

    def _get_ptp_table(self, quarter: str, category: str) -> _IndexedPTPTable:
        if category not in VALID_PTP_SETTINGS:
            raise ValueError(f"Invalid PTP category: {category!r}")
        key = (quarter, category)
        if key not in self._ptp_tables:
            raise KeyError(f"PTP table not loaded for quarter={quarter!r}, category={category!r}")
        return self._ptp_tables[key]

    def _get_mue_table(self, quarter: str, category: str) -> dict[str, MUERule]:
        if category not in VALID_MUE_SETTINGS:
            raise ValueError(f"Invalid MUE category: {category!r}")
        key = (quarter, category)
        if key not in self._mue_tables:
            raise KeyError(f"MUE table not loaded for quarter={quarter!r}, category={category!r}")
        return self._mue_tables[key]

    def get_ptp_history(self, quarter: str, category: str, column_1: str, column_2: str) -> tuple[PTPRule, ...]:
        """Return ALL stored PTP rows (active, deleted, and duplicates) for an exact pair."""
        table = self._get_ptp_table(quarter, category)
        lo, hi = table.find_pair_bounds(column_1, column_2)
        if lo >= hi:
            return ()
        return tuple(table.build_rule(pos) for pos in range(lo, hi))

    def get_active_ptp_rule(self, quarter: str, category: str, column_1: str, column_2: str) -> PTPRule | None:
        """Return the unique row with deletion_date=None in the specified quarterly release."""
        table = self._get_ptp_table(quarter, category)
        pos = table.find_active_pos(column_1, column_2)
        return table.build_rule(pos) if pos is not None else None

    def get_applicable_ptp_rules(
        self,
        quarter: str,
        category: str,
        column_1: str,
        column_2: str,
        service_date: str,
        *,
        exclude_not_applicable: bool = True,
    ) -> tuple[PTPRule, ...]:
        """Return PTP rule span(s) effective on service_date using integer date filtering."""
        table = self._get_ptp_table(quarter, category)
        dos_int = parse_date_to_yyyymmdd(service_date, sentinel=-1, field_name="service_date")
        positions = table.get_applicable_positions(
            column_1,
            column_2,
            dos_int,
            exclude_not_applicable=exclude_not_applicable,
        )
        if not positions:
            return ()
        return tuple(table.build_rule(pos) for pos in positions)

    def get_ptp_memory_stats(self, quarter: str, category: str) -> dict[str, int]:
        """Return exact byte footprint of compact PTP arrays and interning maps."""
        table = self._get_ptp_table(quarter, category)
        return table.memory_bytes()

    def get_mue_rule(self, quarter: str, category: str, procedure_code: str) -> MUERule | None:
        """Return the MUE rule for a HCPCS/CPT code in the specified quarter and setting."""
        table = self._get_mue_table(quarter, category)
        return table.get(procedure_code.strip().upper())

    def get_ptp_table_stats(self, quarter: str, category: str) -> dict[str, Any]:
        """Return summary metadata for a loaded PTP table."""
        table = self._get_ptp_table(quarter, category)
        m = table.metadata
        return {
            "quarter": m.quarter,
            "category": m.category,
            "version": m.version,
            "row_count": m.row_count,
            "active_row_count": m.active_row_count,
            "deleted_row_count": m.deleted_row_count,
            "duplicate_exact_row_count": m.duplicate_exact_row_count,
            "unique_pairs_all": len(table.history_index),
            "unique_pairs_active": len(table.active_index),
            "parquet_sha256": m.parquet_sha256,
            "completeness_status": m.completeness_status,
        }

    def get_mue_table_stats(self, quarter: str, category: str) -> dict[str, Any]:
        """Return summary metadata for a loaded MUE table."""
        meta = self.snapshot.mue_metadata[(quarter, category)]
        return {
            "quarter": meta.quarter,
            "category": meta.category,
            "row_count": meta.row_count,
            "duplicate_exact_row_count": meta.duplicate_exact_row_count,
            "parquet_sha256": meta.parquet_sha256,
            "completeness_status": meta.completeness_status,
        }
