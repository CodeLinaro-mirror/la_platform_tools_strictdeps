/*
 * Copyright (C) 2026 The Android Open Source Project
 *
 * Licensed under the Apache License, Version 2.0 (the "License");
 * you may not use this file except in compliance with the License.
 * You may obtain a copy of the License at
 *
 *      http://www.apache.org/licenses/LICENSE-2.0
 *
 * Unless required by applicable law or agreed to in writing, software
 * distributed under the License is distributed on an "AS IS" BASIS,
 * WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
 * See the License for the specific language governing permissions and
 * limitations under the License.
 */

package com.android.strictdeps

import org.jetbrains.kotlin.diagnostics.DiagnosticReporter
import org.jetbrains.kotlin.fir.analysis.checkers.MppCheckerKind
import org.jetbrains.kotlin.fir.analysis.checkers.context.CheckerContext
import org.jetbrains.kotlin.fir.analysis.checkers.declaration.FirFileChecker
import org.jetbrains.kotlin.fir.declarations.FirFile
import org.jetbrains.kotlin.fir.declarations.FirResolvedImport
import org.jetbrains.kotlin.fir.declarations.fullyExpandedClass
import org.jetbrains.kotlin.fir.resolve.providers.symbolProvider
import org.jetbrains.kotlin.fir.scopes.FirContainingNamesAwareScope
import org.jetbrains.kotlin.fir.scopes.getFunctions
import org.jetbrains.kotlin.fir.scopes.impl.declaredMemberScope
import org.jetbrains.kotlin.fir.symbols.impl.FirAnonymousObjectSymbol
import org.jetbrains.kotlin.fir.symbols.impl.FirCallableSymbol
import org.jetbrains.kotlin.fir.symbols.impl.FirRegularClassSymbol
import org.jetbrains.kotlin.fir.symbols.impl.FirTypeAliasSymbol
import org.jetbrains.kotlin.name.ClassId

/**
 * Checks file-level imports to record used classes, functions, and other symbols. Example: `import
 * com.example.MyClass` -> records `MyClass`.
 */
@OptIn(org.jetbrains.kotlin.DeprecatedForRemovalCompilerApi::class)
internal class FileChecker(
    private val classUsageRecorder: ClassUsageRecorder,
) : FirFileChecker(MppCheckerKind.Common) {
  override fun check(declaration: FirFile, context: CheckerContext, reporter: DiagnosticReporter) {
    declaration.imports.filterIsInstance<FirResolvedImport>().forEach { import ->
      // check for classlike import (class, interface, object, enum, annotation, etc)
      if (import.resolvesToClass(context)) {
        import.classId()?.resolveToClass(context)?.let {
          classUsageRecorder.recordClass(it, context, reporter, import.source)
        }
      } else {
        // check for function import
        val callableBinaryClass = import.resolveToFun(context)?.containerSource?.binaryClass()
        if (callableBinaryClass != null) {
          classUsageRecorder.recordClass(callableBinaryClass, context, reporter, import.source)
        } else {
          // for other symbols, track the parent class
          import.resolvedParentClassId?.resolveToClass(context)?.let {
            classUsageRecorder.recordClass(it, context, reporter, import.source)
          }
        }
      }
    }
  }
}

@Suppress("ReturnCount")
@OptIn(org.jetbrains.kotlin.fir.symbols.SymbolInternals::class)
private fun FirResolvedImport.resolveToFun(context: CheckerContext): FirCallableSymbol<*>? {
  val funName = this.importedName ?: return null
  val topLevelFun =
      context.session.symbolProvider
          .getTopLevelCallableSymbols(packageFqName, funName)
          .firstOrNull()
  if (topLevelFun != null) return topLevelFun

  val parentClassId = resolvedParentClassId ?: return null

  val classSymbol =
      context.session.symbolProvider.getClassLikeSymbolByClassId(parentClassId)
          as? FirRegularClassSymbol ?: return null

  val classMemberScope: FirContainingNamesAwareScope =
      context.session.declaredMemberScope(
          classSymbol.fir,
          memberRequiredPhase = null,
      )

  return classMemberScope.getFunctions(funName).firstOrNull()
}

private fun FirResolvedImport.classId(): ClassId? {
  val importedFqName = importedFqName ?: return null
  if (importedFqName.isRoot || importedFqName.shortName().asString().isEmpty()) return null
  return this.resolvedParentClassId?.createNestedClassId(importedFqName.shortName())
      ?: ClassId.topLevel(importedFqName)
}

// Below is the original private code from the Kotlin compiler
// https://github.com/JetBrains/kotlin/blob/8b7ca9527a55de33e943f8885b34456030ce9b19/compiler/fir/checkers/src/org/jetbrains/kotlin/fir/analysis/checkers/declaration/FirImportsChecker.kt#L232-L259
@Suppress("UnsafeCallOnNullableType", "UnnecessarySafeCall", "ReturnCount")
private fun FirResolvedImport.resolvesToClass(context: CheckerContext): Boolean {
  if (resolvedParentClassId != null) {
    if (isAllUnder) return true
    val parentClass = resolvedParentClassId!!
    val relativeClassName = this.relativeParentClassName ?: return false
    val importedName = this.importedName ?: return false
    val innerClassId =
        ClassId(parentClass.packageFqName, relativeClassName.child(importedName), false)
    return innerClassId.resolveToClass(context) != null
  } else {
    val importedFqName = importedFqName ?: return false
    if (importedFqName.isRoot) return false
    val importedClassId = ClassId.topLevel(importedFqName)
    return importedClassId.resolveToClass(context) != null
  }
}

private fun ClassId.resolveToClass(context: CheckerContext): FirRegularClassSymbol? {
  val classSymbol = context.session.symbolProvider.getClassLikeSymbolByClassId(this) ?: return null
  return when (classSymbol) {
    is FirRegularClassSymbol -> classSymbol
    is FirTypeAliasSymbol -> classSymbol.fullyExpandedClass(context.session)
    is FirAnonymousObjectSymbol -> null
  }
}
