"""Update declared weights within the XHTTP backend only."""
import json
import re
import sys

weights = json.loads(sys.argv[1])
if any(type(weight) is not int or not 0 <= weight <= 256 for weight in weights.values()):
    sys.exit("HAProxy weights must be integers between 0 and 256")
if not any(weights.values()):
    sys.exit("At least one backend must have positive weight")

config = sys.stdin.read()
backend = re.compile(r"(?m)^backend be_xray_xhttp[ \t]*\n(?:[ \t].*\n|\n)*")
matches = list(backend.finditer(config))
if len(matches) != 1:
    sys.exit("Expected one installed be_xray_xhttp backend")

match = matches[0]
section = match.group()
for name, weight in weights.items():
    pattern = rf"(?m)^([ \t]+server[ \t]+{re.escape(name)}[ \t]+[^\n]*?[ \t]+weight[ \t]+)\d+([ \t]*)$"
    section, count = re.subn(pattern, lambda m: f"{m[1]}{weight}{m[2]}", section)
    if count != 1:
        sys.exit(f"Expected one weighted server named {name} in be_xray_xhttp")

sys.stdout.write(config[:match.start()] + section + config[match.end():])
