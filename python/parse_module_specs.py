"""Parse Python strict deps module spec files."""

import collections
from collections.abc import Iterable, Mapping
from collections.abc import Set as AbstractSet
import dataclasses
import json


@dataclasses.dataclass
class ParsedSpecs:
  # The names of packages
  packages: AbstractSet[str]
  # The names of modules
  modules: AbstractSet[str]
  # Mapping between module/package names, and the attributes that are importable
  # from them.
  module_attrs: Mapping[str, AbstractSet[str]]


def parse_module_specs(paths: Iterable[str]) -> ParsedSpecs:
  """Parse module spec files into information for strict_deps_checker.

  Args:
    paths: File path strings to parse.

  Returns:
    3-tuple of (package names, module names, module_attributes), as used
    by strict_deps_checker.
  """
  packages: set[str] = set()
  modules: set[str] = set()
  module_attrs = collections.defaultdict(set)
  for path in paths:
    with open(path) as fp:
      try:
        obj = json.load(fp)
      except json.JSONDecodeError as e:
        raise ValueError(f'Error parsing JSON in: {path}') from e
    path_prefix = f'Module spec file: {path}:'

    if not isinstance(obj, list):
      raise ValueError(
          f'{path_prefix} expected top level list, got {type(obj)}: {obj!r}')

    for i, entry in enumerate(obj):
      prefix = f'{path_prefix}: element {i}:'
      if not isinstance(entry, dict):
        raise ValueError(
            f'{prefix} expected dict, got {type(entry)}: {entry!r}')
      try:
        name = entry['name']
      except KeyError:
        raise ValueError(f'{prefix} missing field "name": {entry!r}') from None
      if not isinstance(name, str):
        raise ValueError(
            f'{prefix} expected str for "name", got {type(name)}: {name!r}')

      try:
        kind = entry['type']
      except KeyError:
        raise ValueError(f'{prefix} missing field "type": {entry!r}') from None

      if kind not in ('PACKAGE', 'MODULE'):
        raise ValueError(
            f'{prefix} expected one of MODULE|PACKAGE for "type", got: {kind!r}'
        )

      if kind == 'PACKAGE':
        packages.add(name)
        attrs = entry.get('importable_package_attributes') or []
        if not isinstance(attrs, list):
          raise ValueError(
              f'{prefix} expected list for "importable_package_attributes", got'
              f' {type(kind)}: {attrs!r}'
          )
        if not all(isinstance(v, str) for v in attrs):
          raise ValueError(
              f'{prefix} expected all values of "importable_package_attributes"'
              f' to be strs, got: {attrs!r}'
          )
        module_attrs[name].update(attrs)
      else:
        modules.add(name)

  # Convert the defaultdict to a plain dict. We don't want missing keys to
  # appear as valid entries after parsing it.
  return ParsedSpecs(packages, modules, dict(module_attrs))
