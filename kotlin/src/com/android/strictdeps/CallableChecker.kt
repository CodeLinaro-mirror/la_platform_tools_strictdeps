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
import org.jetbrains.kotlin.fir.analysis.checkers.declaration.FirCallableDeclarationChecker
import org.jetbrains.kotlin.fir.declarations.FirAnonymousFunction
import org.jetbrains.kotlin.fir.declarations.FirCallableDeclaration
import org.jetbrains.kotlin.fir.declarations.utils.isExtension

/**
 * Checks callable declarations (functions, properties) to record return types, type parameters, and
 * receiver types. Example: `fun <T> foo(): List<T>` -> records `List` and `T`.
 */
@OptIn(org.jetbrains.kotlin.DeprecatedForRemovalCompilerApi::class)
internal class CallableChecker(
    private val classUsageRecorder: ClassUsageRecorder,
) : FirCallableDeclarationChecker(MppCheckerKind.Common) {
  /**
   * Tracks the return type & type parameters of a callable declaration. Function parameters are
   * tracked in [FunctionChecker].
   */
  override fun check(
      declaration: FirCallableDeclaration,
      context: CheckerContext,
      reporter: DiagnosticReporter,
  ) {
    // return type
    declaration.returnTypeRef.let {
      classUsageRecorder.recordTypeRef(it, context, reporter, declaration.source)
    }

    // type params
    declaration.typeParameters.forEach { typeParam ->
      typeParam.symbol.resolvedBounds.forEach { typeParamBound ->
        typeParamBound.let {
          classUsageRecorder.recordTypeRef(it, context, reporter, declaration.source)
        }
      }
    }

    // receiver param for extensions
    if (declaration !is FirAnonymousFunction) {
      declaration.receiverParameter?.typeRef?.let {
        classUsageRecorder.recordTypeRef(
            it,
            context,
            reporter,
            declaration.source,
            // For extension declarations (e.g. fun String.foo()), the receiver type (`String`)
            // is explicitly part of the extension declaration signature, so `isExplicit` evaluates
            // to `true` to enforce direct dependency validation.
            isExplicit = declaration.isExtension,
        )
      }
    }
  }
}
