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
import org.jetbrains.kotlin.fir.analysis.checkers.declaration.FirFunctionChecker
import org.jetbrains.kotlin.fir.declarations.FirFunction

/**
 * Checks function declarations to record the types of their value parameters. Example: `fun
 * doWork(param: MyData)` -> records `MyData`.
 */
@OptIn(org.jetbrains.kotlin.DeprecatedForRemovalCompilerApi::class)
internal class FunctionChecker(
    private val classUsageRecorder: ClassUsageRecorder,
) : FirFunctionChecker(MppCheckerKind.Common) {
  /**
   * Tracks the value parameters of a function declaration. Return type & type parameters are
   * tracked in [CallableChecker].
   */
  override fun check(
      declaration: FirFunction,
      context: CheckerContext,
      reporter: DiagnosticReporter,
  ) {
    // function parameters
    declaration.valueParameters.forEach { valueParam ->
      valueParam.returnTypeRef.let {
        classUsageRecorder.recordTypeRef(it, context, reporter, valueParam.source)
      }
    }
  }
}
