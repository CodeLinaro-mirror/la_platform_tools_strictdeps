"""Utilities for use with the ast module."""

import ast
from collections.abc import Iterable


def src_from_import_node(node: ast.Import | ast.ImportFrom) -> str:
  """Return the source code for an import AST node.

  Args:
    node: The import node to convert to source code

  Returns:
    A source code representation of the node. It may not match the original
    source code because AST's representation is lossy.
  """
  if isinstance(node, ast.Import):
    return _src_from_import(node)
  else:
    return _src_from_import_from(node)


def _src_from_import(node: ast.Import) -> str:
  return f'import {_src_from_import_aliases(node.names)}'


def _src_from_import_from(node: ast.ImportFrom) -> str:
  # node.module is None for "from . import foo"
  from_name = ('.' * node.level) + (node.module or '')
  return f'from {from_name} import {_src_from_import_aliases(node.names)}'


def _src_from_import_aliases(aliases: Iterable[ast.alias]) -> str:
  return ', '.join(_src_from_import_alias(alias) for alias in aliases)


def _src_from_import_alias(alias: ast.alias) -> str:
  if alias.asname:
    return f'{alias.name} as {alias.asname}'
  else:
    return f'{alias.name}'
