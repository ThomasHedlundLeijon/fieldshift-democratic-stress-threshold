"""Minimal JSON Schema validator (the subset the FSRI registry schemas use). Standard library only.

Supported keywords: type, required, properties, additionalProperties (bool), enum, const, pattern,
minLength, maxLength, minimum, items, minItems, uniqueItems, $ref (local "#/$defs/..."), format (date, uri-https).
Unknown keywords raise, so a schema can never silently stop checking something.
"""
import re

SUPPORTED = {"$schema", "$id", "title", "description", "$defs", "type", "required", "properties",
             "additionalProperties", "enum", "const", "pattern", "minLength", "maxLength", "minimum",
             "items", "minItems", "uniqueItems", "$ref", "format", "x-public"}
TYPES = {"object": dict, "array": list, "string": str, "integer": int, "number": (int, float),
         "boolean": bool, "null": type(None)}
DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _type_ok(value, t):
    if t == "integer" and isinstance(value, bool):
        return False
    if t == "number" and isinstance(value, bool):
        return False
    return isinstance(value, TYPES[t])


def validate(instance, schema, root=None, path="$"):
    """Return a list of error strings (empty list means valid)."""
    root = root or schema
    errors = []
    unknown = set(schema) - SUPPORTED
    if unknown:
        raise ValueError(f"unsupported schema keywords at {path}: {sorted(unknown)}")
    if "$ref" in schema:
        ref = schema["$ref"]
        if not ref.startswith("#/$defs/"):
            raise ValueError(f"only local $defs refs are supported: {ref}")
        return validate(instance, root["$defs"][ref.split("/")[-1]], root, path)
    if "type" in schema:
        types = schema["type"] if isinstance(schema["type"], list) else [schema["type"]]
        if not any(_type_ok(instance, t) for t in types):
            return [f"{path}: expected {schema['type']}, got {type(instance).__name__}"]
    if "const" in schema and instance != schema["const"]:
        errors.append(f"{path}: must equal {schema['const']!r}")
    if "enum" in schema and instance not in schema["enum"]:
        errors.append(f"{path}: {instance!r} not in {schema['enum']}")
    if isinstance(instance, str):
        if "minLength" in schema and len(instance) < schema["minLength"]:
            errors.append(f"{path}: shorter than {schema['minLength']}")
        if "maxLength" in schema and len(instance) > schema["maxLength"]:
            errors.append(f"{path}: longer than {schema['maxLength']}")
        if "pattern" in schema and not re.search(schema["pattern"], instance):
            errors.append(f"{path}: does not match {schema['pattern']}")
        fmt = schema.get("format")
        if fmt == "date" and not DATE.match(instance):
            errors.append(f"{path}: not a date (YYYY-MM-DD)")
        if fmt == "uri-https" and not instance.startswith("https://"):
            errors.append(f"{path}: not an https URL")
    if isinstance(instance, (int, float)) and not isinstance(instance, bool):
        if "minimum" in schema and instance < schema["minimum"]:
            errors.append(f"{path}: below {schema['minimum']}")
    if isinstance(instance, dict):
        for key in schema.get("required", []):
            if key not in instance:
                errors.append(f"{path}: missing required field '{key}'")
        props = schema.get("properties", {})
        for key, value in instance.items():
            if key in props:
                errors.extend(validate(value, props[key], root, f"{path}.{key}"))
            elif schema.get("additionalProperties", True) is False:
                errors.append(f"{path}: unexpected field '{key}'")
    if isinstance(instance, list):
        if "minItems" in schema and len(instance) < schema["minItems"]:
            errors.append(f"{path}: fewer than {schema['minItems']} items")
        if schema.get("uniqueItems"):
            seen = [repr(sorted(i.items())) if isinstance(i, dict) else repr(i) for i in instance]
            if len(seen) != len(set(seen)):
                errors.append(f"{path}: items are not unique")
        if "items" in schema:
            for i, item in enumerate(instance):
                errors.extend(validate(item, schema["items"], root, f"{path}[{i}]"))
    return errors
