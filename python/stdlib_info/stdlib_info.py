"""Accessor to get stdlib information."""

from typing import Mapping, Optional, Text, Tuple

from google3.devtools.python.blaze import source_tooling_constants
from google3.devtools.python.stdlib_info import base
from google3.devtools.python.stdlib_info import v3_11
from google3.devtools.python.stdlib_info import v3_12
from google3.devtools.python.stdlib_info import v3_13
from google3.devtools.python.stdlib_info import v3_14

# Re-export some names so that dependents don't have to always depend on both
# :stdlib_info and :base to call the functions and use type annotations.
Stdlib = base.Stdlib

# Major -> minor version mapping
_DEFAULT_MINOR_VERSIONS = {
    3: source_tooling_constants.PYTHON_MINOR_VERSION,
}

_DEFAULT_IMPL = 'cpython'


def _create_stdlib_map() -> Mapping[Tuple[int, int, Text], Stdlib]:
  """Create the global version -> Stdlib lookup map."""
  all_stdlibs = (
      v3_11.STDLIB_CPYTHON,
      v3_11.STDLIB_GOOGLE,
      v3_12.STDLIB_CPYTHON,
      v3_12.STDLIB_GOOGLE,
      v3_13.STDLIB_CPYTHON,
      v3_13.STDLIB_GOOGLE,
      v3_14.STDLIB_CPYTHON,
      v3_14.STDLIB_GOOGLE,
  )
  stdlibs = {}
  for stdlib in all_stdlibs:
    key = stdlib.version.major, stdlib.version.minor, stdlib.implementation
    stdlibs[key] = stdlib

  for major, minor in _DEFAULT_MINOR_VERSIONS.items():
    if (major, minor, _DEFAULT_IMPL) not in stdlibs:
      raise AssertionError(
          'stdlib mapping missing entry for default version {}.{}-{}'.format(
              major, minor, _DEFAULT_IMPL))

  return stdlibs


_STDLIBS = _create_stdlib_map()


def get_stdlib(major: int,
               minor: Optional[int] = None,
               implementation: Optional[Text] = None) -> Stdlib:
  """Returns the stdlib for the given version.

  Args:
    major: The major Python version for the desired standard library.
    minor: An optional minor version to use. If not specified, the default minor
      version for the major version will be used.
    implementation: An optional specific implementation of the standard library
      to match. If not specified, a default standard library will be used.

  Returns:
    Stdlib object of information about the standard library.
  """
  if minor is None:
    minor = _DEFAULT_MINOR_VERSIONS[major]
  if not implementation:
    implementation = _DEFAULT_IMPL

  lib = _STDLIBS.get((major, minor, implementation))
  if not lib:
    raise ValueError('Unknown stdlib version {}.{}-{}'.format(
        major, minor, implementation))
  return lib
