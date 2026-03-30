"""Check if a module only imports modules from direct dependencies."""

from __future__ import annotations

import ast
from collections.abc import Iterable, Iterator, Mapping
from collections.abc import Set as AbstractSet
import os
import os.path
import sys
import tokenize
import traceback

from absl import app
from absl import flags
import attr
import termcolor

from google3.devtools.python.blaze.strictdeps import ast_util
from google3.devtools.python.blaze.strictdeps import parse_module_specs
from google3.devtools.python.blaze.strictdeps import strict_extra_modules
from google3.devtools.python.stdlib_info import stdlib_info
from google3.pyglib.flags.contrib import dict_flag

# Mapping of (module name, from name) -> (line number, source code)
_FoundImports = Mapping[tuple[str, str], tuple[int, str]]

FLAGS = flags.FLAGS
_JSON_ERROR_OUTPUT_CODE = 10

_MODULES_PENDING_REMOVAL = frozenset(
    # Pending removal in Python 3.13.
    # TODO(b/425254516): The explicit exclusion will become unnecessary.
    [
        'audioop',
        'cgi',
        'cgitb',
        'imghdr',
        'mailcap',
        'pipes',
        'telnetlib',
        'xdrlib',
    ]
)


class ParseError(Exception):
  """Raised when a file has parse/syntax errors."""


class Stdlib:
  """Info about the stdlib to be checked against."""

  def __init__(self, stdlib: stdlib_info.Stdlib):
    self.version = stdlib.version
    self.version_str = '{}.{}'.format(*stdlib.version)
    self.modules = stdlib.module_names
    self.module_attrs = stdlib.module_attrs

  @classmethod
  def from_version(cls, version: str):
    major, minor = (int(v) for v in version.split('.'))
    stdlib = stdlib_info.get_stdlib(major, minor, implementation='google')
    return cls(stdlib)

  def to_modules(self) -> Mapping[str, _Module]:
    """Converts to a map of _Module."""
    modules = {}
    for name in self.modules:
      if name.partition('.')[0] in _MODULES_PENDING_REMOVAL:
        continue
      # is_pkg=False isn't entirely accurate, but since this is the stdlib,
      # it isn't a problem in practice.
      modules[name] = _Module(
          name=name,
          is_package=False,
          filename='',
          ignore_absorb=True,
          # Pass along any known attributes for completeness. is_package=False
          # means they should be ignored, though.
          attributes=self.module_attrs.get(name))
    return modules


flags.DEFINE_string('target', None, 'The target being checked')
flags.DEFINE_string('out', None, 'Output file to write the results.')
dict_flag.DEFINE_dict('src_map', None,
                      'Mapping of module names to their source files')
flags.DEFINE_list(
    'deps', [],
    'List of mod_type:module_name strings names that are available to '
    '--src_map. mod_type should be "pkg" or "mod", to denote modules that are '
    'packages or modules, respectively.')
flags.DEFINE_string(
    'python_version', None,
    'What version of Python the source is validated against. This '
    'determines what stdlib is used and what syntax is used.')

_DEP_MODULE_SPEC_PATHS = flags.DEFINE_multi_string(
    'dep_module_specs', [],
    'File with JSON-encoded module information. See go/py-strict-deps-mod-specs'
)


@attr.s
class _ErrorInfo:
  line_num: int = attr.ib()
  source: str = attr.ib()
  error_msg: str = attr.ib()


class _ModuleRegistry:
  """Keeps track of known modules and tells if modules exist."""

  def __init__(self, allowed_imports: Mapping[str, _Module]):
    """Creates an instance.

    Args:
      allowed_imports: Mapping of allowed module names to their information.
    """
    # Convert the mapping to our own mutable mapping.
    self._allowed_imports = dict(allowed_imports)

  def add_module(self, module: _Module) -> None:
    if module.name in self._allowed_imports:
      self._allowed_imports[module.name].absorb(module)
    else:
      self._allowed_imports[module.name] = module

  def add_modules(self, modules: Iterable[_Module]) -> None:
    for module in modules:
      self.add_module(module)

  def add_modules_from_spec(
      self, parsed_spec: parse_module_specs.ParsedSpecs) -> None:
    for name in parsed_spec.packages:
      self.add_module(
          _Module(
              name=name,
              is_package=True,
              attributes=parsed_spec.module_attrs.get(name)))
    for name in parsed_spec.modules:
      self.add_module(
          _Module(
              name=name,
              is_package=False,
              attributes=parsed_spec.module_attrs.get(name)))

  def find_module(self, mod_name: str, from_name: str) -> tuple[str, str]:
    """Tell if a module exists for an import, and tell its module name.

    This is used to determine if an import is of a known module, and if
    a from-import style import was of a sub-module or attribute of
    a module.

    Examples:
      mod_name=typing, from_name=Text -> True, 'typing'
      mod_name=os, from_name=path -> True, 'os.path'
      mod_name=os.path, from_name=<empty> -> True, os.path
      # Only a small subset of module attributes are known, hence
      # "join" will be treated as a module name.
      mod_name=os.path, from_name=join -> False, os.path.join

    Args:
      mod_name: Fully qualified module name.
      from_name: The name of an object imported from `mod_name`. If the
        originating import was no a 'from-import' style import, this is empty.
        If set, then an attempt is made to determine whether `from_name` is a
        sub-module of `mod_name`, or an attribute in `mod_name`. If it can't be
        determined, then it's assumed to be a sub-module.

    Returns:
      A Tuple[resolved_name, error_msg], where:
      `resolved_name` is the name of the module the import parts resolved to.
      `error_msg` is an error message if the import has a problem, or an empty
      string if there was no error.
    """
    # Plain "import mod_name" statement
    if not from_name:
      if mod_name in self._allowed_imports:
        return (mod_name, '')
      else:
        return (mod_name, 'Module not provided by a direct dep')

    # Otherwise, we have a "from X import Y" statement and have to
    # figure out what the module is and whether it's a package or not.
    full_name = f'{mod_name}.{from_name}'

    # Happy path: it's the name of a module provided by a dependency
    if full_name in self._allowed_imports:
      return (full_name, '')

    # TODO(b/161744323): This error is a bit misleading because it reports
    # the mod_name as the problem, when often it's the missing from_name
    # sub-module.
    if mod_name not in self._allowed_imports:
      error = f'Module "{mod_name}" not provided by a direct dep'
      return (mod_name, error)

    module = self._allowed_imports[mod_name]
    # Importing a name from a module
    if not module.is_package:
      return (mod_name, '')

    # Otherwise, we're importing _something_ from a package, and its one
    # of two possible cases:
    #   1. An attribute from the package (or "*")
    #   2. A sub-module, but it's a missing dependency
    # Note: "sub-module, but NOT missing dependency" was handled further up.

    # Case 1: Is it a known attribute? If so, success
    if from_name == '*':
      return (mod_name, '')

    if module.attributes:
      if from_name in module.attributes:
        return (mod_name, '')
      else:
        # Importing names from packages is less common than modules, so
        # prefer to report it as a missing dependency.
        error = (
            f'Module "{full_name}" not provided by a direct dep (or'
            f' "{from_name}" is an unknown attribute of "{mod_name}")'
        )
        return (mod_name, error)
    else:
      # Otherwise, it's ambiguous. We don't have any attribute information, so
      # it might just be the package needs to create a module spec. But a
      # missing dependency is also a possibility.

      error = (
          'Ambiguous import: "{name}" from package "{pkg}": cannot determine '
          'whether "{name}" is an attribute on the package, or a module '
          'not provided by a direct dependency. See '
          'go/py-strict-deps#package-imports')
      error = error.format(name=from_name, pkg=mod_name)
      return (mod_name, error)


class _Module:
  """Information about a module (or package).

  Attributes:
    name: the module name
    is_package: if the module is a package
    filename: file path to the module, if any; may be empty string.
    attributes: set of known attribute names.
    ignore_absorb: True if this module should ignore another module being merged
      into it, False otherwise. This is used in cases like the stdlib and
      backports. A backport provides the same name, and may otherwise be a valid
      import, but sys.path favors the stdlib version.
  """

  def __init__(
      self,
      *,
      name: str,
      is_package: bool,
      filename: str = '',
      attributes: AbstractSet[str] | None = None,
      ignore_absorb: bool = False,
  ):
    self.name = name
    self.is_package = is_package
    self.filename = filename or ''
    # attributes may be a FrozenSet, so convert it to a mutable one for us.
    self.attributes: set[str] = set(attributes) if attributes else set()
    self.ignore_absorb = ignore_absorb

  def absorb(self, other: _Module):
    """Merge `other` into `self`."""
    if self.ignore_absorb:
      return

    if other.name != self.name:
      raise ValueError(
          f'Cannot absorb {self.name}: name mismatch: got {other.name!r},'
          f' expected {self.name!r}'
      )
    if self.is_package != other.is_package:
      raise RuntimeError(
          f'is_package mismatch: {self.name}: {self.is_package} vs'
          f' {other.is_package}'
      )
    if not self.filename and other.filename:
      self.filename = other.filename
    self.attributes.update(other.attributes)

  @classmethod
  def from_dep_str(cls, dep_str: str) -> _Module:
    mod_type, name = dep_str.split(':', 1)
    return cls(is_package=mod_type == 'pkg', name=name, filename='')

  @classmethod
  def from_src_tuple(cls, src_tuple: tuple[str, str]) -> _Module:
    name, filename = src_tuple
    return cls(
        is_package='/__init__.' in filename, name=name, filename=filename)

  def __repr__(self):
    return f'_Module({self.name}, is_package={self.is_package})'


def _check_target(
    target: str,
    src_map: Mapping[str, str],
    dep_modules: Iterable[str],
    stdlib: Stdlib,
    dep_module_spec_paths,
) -> tuple[bool, str]:
  """Check if a target's deps are strict."""
  direct_mods = {_Module.from_src_tuple(item) for item in src_map.items()}
  direct_mods.update(dep_modules)
  registry = _create_module_registry(direct_mods, stdlib, dep_module_spec_paths)

  # dict has deterministic order.
  bad_imports = {}
  for src_modname, src_file in src_map.items():
    disallowed = _check_file(src_modname, src_file, registry)
    if disallowed:
      bad_imports[src_file] = disallowed

  # Sort the mods for deterministic output
  output = _create_output(target, bad_imports)
  return not bool(bad_imports), output


def _create_module_registry(
    direct_mods: Iterable[_Module],
    stdlib: Stdlib,
    dep_module_spec_paths: list[str],
) -> _ModuleRegistry:
  """Create the module registry for known/allowed modules."""
  # Add the stdlib first, because they take precedence over backports.
  registry = _ModuleRegistry(stdlib.to_modules())

  # Add the extra stuff next, which are implicit modules always available.
  registry.add_modules(_get_extra_modules())

  # Then add the target-specific ones
  registry.add_modules(direct_mods)
  parsed_specs = parse_module_specs.parse_module_specs(dep_module_spec_paths)
  registry.add_modules_from_spec(parsed_specs)

  return registry


def _get_extra_modules() -> Iterator[_Module]:
  for name in strict_extra_modules.MODULES:
    yield _Module(name=name, is_package=False)
  for name in strict_extra_modules.PACKAGES:
    yield _Module(
        name=name,
        is_package=True,
        attributes=strict_extra_modules.PACKAGE_ATTRS.get(name),
    )


def _check_file(
    src_modname: str,
    src_file: str,
    registry: _ModuleRegistry,
) -> dict[str, _ErrorInfo]:
  """Check the imports of a file, telling which are allowed/disallowed."""
  found_imports = _get_imports(src_modname, src_file)

  disallowed = {}
  for (mod_name, from_name), (line_num, source) in found_imports.items():
    mod_name, error = registry.find_module(mod_name, from_name)
    info = _ErrorInfo(line_num=line_num, source=source, error_msg=error)
    if error:
      disallowed[mod_name] = info

  # Use sorted, ordered dictionaries for deterministic build output.
  return dict(sorted(disallowed.items()))


def _get_imports(src_modname: str, src_file: str) -> _FoundImports:
  """Get imports to check for the source file."""
  return _get_imports_ast(src_modname, src_file)


def _get_imports_ast(src_modname: str, src_file: str) -> _FoundImports:
  """Return the found imports using the ast module."""
  # tokenize.open handles encoding headers
  with tokenize.open(src_file) as fp:
    source = fp.read()

  module = ast.parse(source, filename=src_file)

  import_nodes = [
      node for node in module.body
      if isinstance(node, (ast.Import, ast.ImportFrom))
  ]

  found = {}
  for node in import_nodes:
    if isinstance(node, ast.Import):
      names = {(alias.name, '') for alias in node.names}
    else:
      if node.level:
        mod_name = _resolve_relative_import(src_modname,
                                            src_file.endswith('/__init__.py'),
                                            node.level, node.module)
      else:
        mod_name = node.module
      names = {(mod_name, alias.name) for alias in node.names}

    source = ast_util.src_from_import_node(node)
    for name_pair in names:
      found[name_pair] = (node.lineno, source)

  return found


def _resolve_relative_import(importer_name, importer_is_package, level,
                             from_module):
  """Resolve a relative import to its fully qualified name."""
  package_parts = importer_name.split('.')
  if not importer_is_package:
    del package_parts[-1]

  # Subtract one because the name we're resolving relative to is the package
  # name, and `level` refers to the number of leading dots in the statement,
  # so a single dot means "current package" not "parent package"
  level -= 1

  # NOTE: We don't use negative indexing because if level=0, then it would
  # give the wrong result.
  del package_parts[len(package_parts) - level:]

  base = '.'.join(package_parts)
  if from_module:
    return base + '.' + from_module
  else:
    return base


def _create_output(
    target: str,
    violations: Mapping[str, Mapping[str, _ErrorInfo]],
) -> str:
  """Format the findings into a string."""
  lines = []
  if violations:
    target_dir, target_base = target.rsplit(':', 1)
    target_base = _magenta_bold(target_base)
    lines.append(
        '{} Strict deps violations: {}:{}'.format(
            _bold('ERROR:', color='red'),
            target_dir,
            target_base,
        )
    )
  else:
    lines.append(f'PASS: {target}')

  for src, src_violations in violations.items():
    src_dir, src_base = os.path.split(src)
    lines.append(
        f'  In {src_dir}/{_magenta_bold(src_base)}, no direct deps found for'
        ' imports:'
    )
    for error_info in src_violations.values():
      lines.append(
          f'    line {error_info.line_num}: {error_info.source}:'
          f' {error_info.error_msg}'
      )
    lines.append('')

  return '\n'.join(lines)


def _red_bold(s: str) -> str:
  return _bold(s, color='red')


def _magenta_bold(s: str) -> str:
  return _bold(s, color='magenta')


def _bold(s: str, color: str) -> str:
  return termcolor.colored(s, color=color, attrs=['bold'])


def _touch_output(filename: str) -> None:
  with open(filename, 'w'):
    pass


def _write_error(output: str, target: str) -> None:
  """Write errors to stderr so they show up during Blaze build."""
  print(output, file=sys.stderr)
  print('', file=sys.stderr)
  print(
      'Use --norun_validations to temporarily turn off strict deps check during'
      ' development.',
      file=sys.stderr,
  )
  print('Bug? http://go/py-strict-deps-bug', file=sys.stderr)
  print('', file=sys.stderr)
  print('*** Please fix target dependencies. ***', file=sys.stderr)
  print('', file=sys.stderr)
  print(f'build_cleaner {target}', file=sys.stderr)
  print('', file=sys.stderr)


def _main_internal(
    target: str,
    src_map: Mapping[str, str],
    deps: list[str],
    out_path: str,
    python_version: str,
    dep_module_spec_paths: list[str],
) -> int:
  """Internal method called for testing."""
  deps = {_Module.from_dep_str(dep) for dep in deps}

  # dict has deterministic order.
  src_map = dict(sorted(src_map.items()))
  stdlib = Stdlib.from_version(python_version)
  try:
    passed, output = _check_target(  # pytype: disable=wrong-arg-types  # always-use-return-annotations
        target,
        src_map,
        deps,
        stdlib,
        dep_module_spec_paths=dep_module_spec_paths,
    )
  except SyntaxError:
    # Printing the stack trace of strict_deps_checker is unuseful for users
    # when there's a syntax error in their code. Thus hide everything else
    # except the error message and exit.
    traceback.print_exc(limit=0)
    return 1

  # Always write the output, otherwise Blaze won't be happy the output
  # file wasn't generated.
  _touch_output(out_path)

  if not passed:
    _write_error(output, target)
    return 1
  else:
    return 0


def main(unused_argv: list[str]) -> int:
  if not FLAGS.target:
    raise app.UsageError('--target is required')

  if not FLAGS.src_map:
    raise app.UsageError('--src_map was empty: at least one entry is required')

  if not FLAGS.out:
    raise app.UsageError('--out is required')

  return _main_internal(
      FLAGS.target,
      FLAGS.src_map,
      FLAGS.deps,
      FLAGS.out,
      f'{sys.version_info.major}.{sys.version_info.minor}',
      dep_module_spec_paths=_DEP_MODULE_SPEC_PATHS.value,
  )


if __name__ == '__main__':
  app.run(main)
