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
backend = re.compile(r"(?m)^backend be_xray_xhttp[ \t]*\n"
                     r"(?:(?:[ \t][^\n]*|#[^\n]*)\n|\n)*")
matches = list(backend.finditer(config))
if len(matches) != 1:
    sys.exit("Expected one installed be_xray_xhttp backend")

match = matches[0]
section = match.group()
servers = re.findall(r"(?m)^[ \t]+server[ \t]+(\S+)", section)
if len(servers) != len(weights) or set(servers) != weights.keys():
    sys.exit("Installed XHTTP servers must match the declared weights exactly")
if re.search(r"(?m)^[ \t]+server-template[ \t]+", section):
    sys.exit("Dynamic XHTTP servers are outside the declared weights")

for name, weight in weights.items():
    pattern = rf"(?m)^([ \t]+server[ \t]+{re.escape(name)}[ \t]+[^\n#]*?)([ \t]*(?:#.*)?)$"

    def render_server(match):
        server, comment = match.groups()
        weighted, updated = re.subn(r"(?<!\S)weight[ \t]+\d+(?=[ \t]|$)", f"weight {weight}", server)
        if not updated:
            weighted += f" weight {weight}"
        return weighted + comment

    section, count = re.subn(pattern, render_server, section)
    if count != 1:
        sys.exit(f"Expected one server named {name} in be_xray_xhttp")

sys.stdout.write(config[:match.start()] + section + config[match.end():])
