"""Base classes for building stdlib information."""

import collections
from typing import AbstractSet, Mapping, Text, Tuple


class Stdlib(object):
  """Information about a Python version's standard library."""

  def __init__(self, version: Tuple[int, int], implementation: Text,
               module_names: AbstractSet[Text],
               module_attrs: Mapping[Text, AbstractSet[Text]]):
    """Package-private: do not call."""
    self._version = Version(*version)
    self._implementation = implementation
    self._module_names = module_names
    self._module_attrs = module_attrs

  @property
  def version(self) -> 'Version':
    return self._version

  @property
  def implementation(self) -> Text:
    return self._implementation

  @property
  def module_names(self) -> AbstractSet[Text]:
    return self._module_names

  @property
  def module_attrs(self) -> Mapping[Text, AbstractSet[Text]]:
    return self._module_attrs

  def is_stdlib_module(self, name: Text) -> bool:
    return name.split('.', 1)[0] in self._module_names

  def __repr__(self):
    return 'Stdlib(version={s.version}, impl={s.implementation})'.format(s=self)


Version = collections.namedtuple('Version', 'major minor')
