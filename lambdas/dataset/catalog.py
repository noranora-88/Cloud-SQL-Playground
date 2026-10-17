"""Sample dataset manifests: read datasets/<id>/dataset.json from the package and validate them."""

import json
import os
import re

DATASETS_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "datasets")
NAME_RE = re.compile(r"[a-z_][a-z0-9_]{0,40}")
TYPE_RE = re.compile(r"INTEGER|BIGINT|TEXT|DATE|TIMESTAMP|BOOLEAN|NUMERIC\([1-9]\d?,\d\d?\)")
DATASET_LEVELS = ("easy", "medium", "hard")
EXERCISE_LEVELS = (1, 2, 3)
SKILLS = ("WHERE", "ORDER BY", "LIMIT", "JOIN", "LEFT JOIN", "self join", "GROUP BY", "HAVING", "aggregate",
          "NULL", "subquery", "EXISTS", "CTE", "recursive CTE", "window", "ROLLUP", "date", "UPDATE", "DELETE")
EXERCISE_KEYS = ("id", "level", "title", "prompt", "skills", "hint", "solution")
ALIASES = {"academic_records": "school", "students": "school", "ecommerce": "shop", "store": "shop"}

_catalog = None


class ManifestError(ValueError):
    """A dataset.json file breaks a rule; the message names the file."""


class UnknownDataset(ValueError):
    """The request names a dataset that this service does not have."""


def _check(condition, where, reason):
    if not condition:
        raise ManifestError(f"{where}: {reason}")


def _is_name(value):
    return isinstance(value, str) and NAME_RE.fullmatch(value) is not None


def _is_count(value, minimum):
    return isinstance(value, int) and not isinstance(value, bool) and value >= minimum


def _is_text(value):
    return isinstance(value, str) and value.strip() != ""


def _name_list(value):
    return isinstance(value, list) and value and all(isinstance(item, str) for item in value) \
        and len(set(value)) == len(value)


def foreign_key_name(table, columns):
    """Name of the constraint that importer.import_dataset gives a foreign key of ``table``."""
    return f"fk_{table}_{'_'.join(columns)}"


def validate_manifest(manifest, folder):
    """Raise ManifestError unless ``manifest``, the parsed dataset.json of ``folder``, is valid."""
    where = f"datasets/{folder}/dataset.json"
    _check(isinstance(manifest, dict), where, "must be a JSON object")
    _check(_is_name(folder) and manifest.get("dataset_id") == folder, where, "dataset_id must equal the folder name")
    for key in ("name", "description"):
        _check(_is_text(manifest.get(key)), where, f"{key} is required")
    _check(manifest.get("level") in DATASET_LEVELS, where, "level must be easy, medium or hard")
    _check(_is_count(manifest.get("version"), 1), where, "version must be a positive integer")
    tables = manifest.get("tables")
    _check(isinstance(tables, list) and tables, where, "tables must be a non-empty list")

    seen = {}
    for table in tables:
        _check(isinstance(table, dict) and _is_name(table.get("name")), where, "bad table name")
        name = table["name"]
        _check(name not in seen, where, f"table {name} is listed twice")
        _check(_is_count(table.get("rows"), 0), where, f"{name}: rows must be a non-negative integer")
        columns = table.get("columns")
        _check(isinstance(columns, list) and columns, where, f"{name}: columns must be a non-empty list")
        names = []
        for column in columns:
            _check(isinstance(column, dict) and _is_name(column.get("name")), where, f"{name}: bad column name")
            kind = column.get("type")
            _check(isinstance(kind, str) and TYPE_RE.fullmatch(kind), where,
                   f"{name}.{column['name']}: type {kind!r} is not allowed")
            names.append(column["name"])
        _check(len(set(names)) == len(names), where, f"{name}: duplicate column")
        key = table.get("primary_key")
        _check(_name_list(key) and all(column in names for column in key), where,
               f"{name}: primary_key must list columns of the table")
        seen[name] = {"columns": names, "primary_key": key}  # before the foreign keys: a table may refer to itself
        foreign_keys = table.get("foreign_keys")
        _check(isinstance(foreign_keys, list), where, f"{name}: foreign_keys must be a list")
        constraints = set()  # importer.import_dataset names each foreign key with foreign_key_name
        for foreign_key in foreign_keys:
            _check(isinstance(foreign_key, dict) and isinstance(foreign_key.get("references"), dict), where,
                   f"{name}: bad foreign key")
            own, target = foreign_key.get("columns"), foreign_key["references"]
            _check(_name_list(own) and all(column in names for column in own), where,
                   f"{name}: a foreign key names a column the table does not have")
            _check(_is_name(target.get("table")) and target["table"] in seen, where,
                   f"{name}: a foreign key must refer to this table or to an earlier one")
            _check(target.get("columns") == seen[target["table"]]["primary_key"], where,
                   f"{name}: a foreign key must refer to the primary key of {target['table']}")
            _check(len(own) == len(target["columns"]), where, f"{name}: foreign key column counts differ")
            constraint = foreign_key_name(name, own)
            _check(len(constraint) <= 63, where,
                   f"{name}: foreign key name {constraint} is longer than 63 characters (PostgreSQL's limit)")
            _check(constraint not in constraints, where,
                   f"{name}: two foreign keys would both be named {constraint}; give them different columns")
            constraints.add(constraint)

    exercises = manifest.get("exercises")
    _check(isinstance(exercises, list), where, "exercises must be a list")
    ids = set()
    for exercise in exercises:
        _check(isinstance(exercise, dict) and isinstance(exercise.get("id"), str)
               and exercise["id"].startswith(f"{folder}-"), where, "an exercise id must start with the dataset id")
        _check(exercise["id"] not in ids, where, f"exercise {exercise['id']} is listed twice")
        ids.add(exercise["id"])
        prefix = f"exercise {exercise['id']}"
        _check(exercise.get("level") in EXERCISE_LEVELS and not isinstance(exercise["level"], bool), where,
               f"{prefix}: level must be 1, 2 or 3")
        for key in ("title", "prompt", "hint", "solution"):
            _check(_is_text(exercise.get(key)), where, f"{prefix}: {key} is required")
        skills = exercise.get("skills")
        _check(_name_list(skills) and all(skill in SKILLS for skill in skills), where,
               f"{prefix}: skills must be a non-empty list from catalog.SKILLS")


def load_catalog(directory=None):
    """Return {dataset_id: manifest} for every datasets/<id>/dataset.json, easiest dataset first.

    The packaged catalog is read once per container. ``directory`` is for tests and is not cached.
    Files are read as UTF-8 whatever the locale of the machine is.
    """
    global _catalog
    if directory is None and _catalog is not None:
        return _catalog
    root = directory or DATASETS_DIR
    found = {}
    for folder in sorted(os.listdir(root)):
        path = os.path.join(root, folder, "dataset.json")
        if not os.path.isfile(path):
            continue
        try:
            with open(path, encoding="utf-8") as handle:
                manifest = json.load(handle)
        except ValueError as exc:
            raise ManifestError(f"datasets/{folder}/dataset.json: not valid JSON ({exc})") from exc
        validate_manifest(manifest, folder)
        found[folder] = manifest
    if not found:
        raise ManifestError(f"{root}: no dataset.json found")
    owners, constraint_owners = {}, {}
    for dataset_id, manifest in found.items():
        for table in manifest["tables"]:
            owner = owners.setdefault(table["name"], dataset_id)
            _check(owner == dataset_id, f"datasets/{dataset_id}/dataset.json",
                   f"table {table['name']} is also in dataset {owner}")
            # Datasets share one schema, so a constraint name must be unique across the catalog.
            for foreign_key in table["foreign_keys"]:
                constraint = foreign_key_name(table["name"], foreign_key["columns"])
                first_dataset, first_table = constraint_owners.setdefault(constraint, (dataset_id, table["name"]))
                _check(first_table == table["name"], f"datasets/{dataset_id}/dataset.json",
                       f"foreign key name {constraint} is also used by table {first_table} of dataset {first_dataset}")
    ordered = dict(sorted(found.items(), key=lambda item: (DATASET_LEVELS.index(item[1]["level"]), item[0])))
    if directory is None:
        _catalog = ordered
    return ordered


def normalize_dataset_id(dataset_id):
    """Map a request value to a dataset id; an empty value means school. Raise UnknownDataset otherwise."""
    if not dataset_id:
        return "school"
    datasets = load_catalog()
    if isinstance(dataset_id, str):
        dataset_id = ALIASES.get(dataset_id, dataset_id)
        if dataset_id in datasets:
            return dataset_id
    raise UnknownDataset(f"Unknown dataset_id; use one of: {', '.join(datasets)}")


def get_dataset(dataset_id):
    """Return the manifest of a dataset named by id or alias."""
    return load_catalog()[normalize_dataset_id(dataset_id)]


def s3_key(dataset, table):
    """Key of one table's CSV in the data bucket. The version keeps files of an older manifest unused.

    Any change to a CSV must raise ``version`` in the manifest. Otherwise a stale copy in the
    bucket with the same header and row count would still be used.
    """
    return f"datasets/v{dataset['version']}/{dataset['dataset_id']}/{table}.csv"


def public_listing():
    """The datasets as GET /datasets returns them (docs/api.md)."""
    return [{
        "dataset_id": dataset["dataset_id"],
        "name": dataset["name"],
        "description": dataset["description"],
        "tables": [table["name"] for table in dataset["tables"]],
        "level": dataset["level"],
        "row_counts": {table["name"]: table["rows"] for table in dataset["tables"]},
        "exercises": [{key: exercise[key] for key in EXERCISE_KEYS} for exercise in dataset["exercises"]],
    } for dataset in load_catalog().values()]
