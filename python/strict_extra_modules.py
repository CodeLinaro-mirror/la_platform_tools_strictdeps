"""Random extra modules and module info that strict deps needs to know."""
from collections.abc import Mapping

# Packages that are always available
PACKAGES: frozenset[str] = frozenset(['google3'])

# Modules that are always available
MODULES: frozenset[str] = frozenset()

# Attributes that can be imported from `PACKAGES`
PACKAGE_ATTRS: Mapping[str, frozenset[str]] = {}
