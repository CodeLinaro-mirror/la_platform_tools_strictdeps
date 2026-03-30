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
import org.jetbrains.kotlin.fir.analysis.checkers.declaration.FirClassLikeChecker
import org.jetbrains.kotlin.fir.declarations.FirClassLikeDeclaration
import org.jetbrains.kotlin.fir.resolve.getSuperTypes

/**
 * Checks class-like declarations to record the class itself and its explicit direct supertypes.
 * Example: `class MyImpl : MyInterface` -> records `MyImpl` and `MyInterface`.
 */
@OptIn(org.jetbrains.kotlin.DeprecatedForRemovalCompilerApi::class)
internal class ClassLikeChecker(
    private val classUsageRecorder: ClassUsageRecorder,
) : FirClassLikeChecker(MppCheckerKind.Common) {
  override fun check(
      declaration: FirClassLikeDeclaration,
      context: CheckerContext,
      reporter: DiagnosticReporter,
  ) {
    declaration.symbol.let {
      classUsageRecorder.recordClass(it, context, reporter, declaration.source)
    }
    // [recordClass] also handles supertypes, but this marks direct supertypes as explicit
    declaration.symbol.getSuperTypes(context.session, recursive = false).forEach {
      classUsageRecorder.recordConeType(it, context, reporter, declaration.source)
    }
  }
}
