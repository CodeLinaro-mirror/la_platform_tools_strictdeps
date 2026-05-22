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
import org.jetbrains.kotlin.fir.analysis.checkers.expression.FirQualifiedAccessExpressionChecker
import org.jetbrains.kotlin.fir.expressions.FirFunctionCall
import org.jetbrains.kotlin.fir.expressions.FirQualifiedAccessExpression
import org.jetbrains.kotlin.fir.expressions.arguments
import org.jetbrains.kotlin.fir.expressions.toResolvedCallableSymbol
import org.jetbrains.kotlin.fir.references.toResolvedFunctionSymbol
import org.jetbrains.kotlin.fir.types.isExtensionFunctionType
import org.jetbrains.kotlin.fir.types.isUnit
import org.jetbrains.kotlin.fir.types.resolvedType

/**
 * Checks qualified access expressions (e.g. function calls, property accesses) to record return
 * types, type arguments, and dispatch receivers. Example: `myObject.doSomething<String>()` ->
 * records types of `myObject`, `doSomething`'s return type, and `String`.
 */
@OptIn(org.jetbrains.kotlin.DeprecatedForRemovalCompilerApi::class)
internal class QualifiedAccessChecker(
    private val classUsageRecorder: ClassUsageRecorder,
) : FirQualifiedAccessExpressionChecker(MppCheckerKind.Common) {
  override fun check(
      expression: FirQualifiedAccessExpression,
      context: CheckerContext,
      reporter: DiagnosticReporter,
  ) {
    // track function's owning class
    val resolvedCallableSymbol = expression.toResolvedCallableSymbol()
    resolvedCallableSymbol?.containerSource?.binaryClass()?.let {
      classUsageRecorder.recordClass(
          it,
          context = context,
          reporter = reporter,
          source = expression.source,
      )
    }

    // track return type
    resolvedCallableSymbol?.resolvedReturnTypeRef?.let {
      classUsageRecorder.recordTypeRef(
          it,
          context,
          reporter,
          expression.source,
          collectTypeArguments = false,
          // The return type of a function/property call is determined by its declaration.
          // We set `isExplicit = false` because the caller is not responsible for explicitly
          // declaring dependencies on return types they don't directly assign or reference.
          isExplicit = false,
      )
    }

    // type arguments
    resolvedCallableSymbol?.typeParameterSymbols?.forEach { typeParam ->
      typeParam.resolvedBounds.forEach {
        classUsageRecorder.recordTypeRef(it, context, reporter, expression.source)
      }
    }

    // track fun parameter types based on referenced function
    expression.calleeReference.toResolvedFunctionSymbol()?.valueParameterSymbols?.forEach {
        valueParam ->
      valueParam.resolvedReturnTypeRef.let {
        classUsageRecorder.recordTypeRef(
            it,
            context,
            reporter,
            expression.source,
            // Parameter types (including default values) belong to the called function's signature.
            // The caller is not responsible for declaring these types explicitly, so we set
            // `isExplicit = false` to prevent false-positive strict deps violations.
            isExplicit = false,
        )
      }
    }
    // track fun arguments actually passed
    (expression as? FirFunctionCall)
        ?.arguments
        ?.map { it.resolvedType }
        ?.forEach {
          classUsageRecorder.recordConeType(
              it,
              context,
              reporter,
              expression.source,
              isExplicit = !it.isExtensionFunctionType,
          )
        }

    // track dispatch receiver
    expression.dispatchReceiver?.resolvedType?.let {
      if (!it.isUnit) {
        classUsageRecorder.recordConeType(
            it,
            context,
            reporter,
            expression.source,
            // The dispatch receiver is resolved implicitly during member/extension selection.
            // Since the caller does not explicitly name the receiver type in the access block,
            // we set `isExplicit = false` to bypass strict deps checks.
            isExplicit = false,
        )
      }
    }
  }
}
