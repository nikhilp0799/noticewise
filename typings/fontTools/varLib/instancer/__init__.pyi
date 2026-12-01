# Minimal type stubs for fontTools 4.x (see fontTools/__init__.pyi and ttLib/__init__.pyi).
# instantiateVariableFont is camelCase upstream; it resolves through __getattr__ as Any.
from typing import Any

def __getattr__(name: str) -> Any: ...
