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

import org.jetbrains.kotlin.KtSourceElement
import org.jetbrains.kotlin.cli.common.messages.CompilerMessageSeverity
import org.jetbrains.kotlin.cli.common.messages.MessageCollector
import org.jetbrains.kotlin.descriptors.SourceElement
import org.jetbrains.kotlin.diagnostics.DiagnosticReporter
import org.jetbrains.kotlin.fir.analysis.checkers.context.CheckerContext
import org.jetbrains.kotlin.fir.declarations.utils.sourceElement
import org.jetbrains.kotlin.fir.resolve.providers.symbolProvider
import org.jetbrains.kotlin.fir.symbols.impl.FirClassLikeSymbol
import org.jetbrains.kotlin.fir.symbols.impl.FirClassSymbol
import org.jetbrains.kotlin.fir.types.ConeKotlinType
import org.jetbrains.kotlin.fir.types.FirTypeRef
import org.jetbrains.kotlin.fir.types.classId
import org.jetbrains.kotlin.fir.types.coneType
import org.jetbrains.kotlin.fir.types.forEachType
import org.jetbrains.kotlin.load.kotlin.JvmPackagePartSource
import org.jetbrains.kotlin.load.kotlin.KotlinJvmBinarySourceElement
import org.jetbrains.kotlin.name.ClassId
import org.jetbrains.kotlin.serialization.deserialization.descriptors.DeserializedContainerSource

/**
 * Resolves compiler symbols to jar paths and verifies they are in the allowed direct dependencies.
 */
class ClassUsageRecorder(
    private val allowedJars: Set<String>,
    private val exemptJars: Set<String>,
    private val isErrorMode: Boolean,
    private val messageCollector: MessageCollector,
) {
  private val seenClasses = mutableSetOf<Pair<ClassId, Boolean>>()

  internal fun recordTypeRef(
      typeRef: FirTypeRef,
      context: CheckerContext,
      reporter: DiagnosticReporter,
      source: KtSourceElement? = null,
      collectTypeArguments: Boolean = true,
      isExplicit: Boolean = true,
  ) {
    recordConeType(typeRef.coneType, context, reporter, source, collectTypeArguments, isExplicit)
  }

  /** Extracts and records class usage from a resolved [ConeKotlinType]. */
  internal fun recordConeType(
      coneKotlinType: ConeKotlinType,
      context: CheckerContext,
      reporter: DiagnosticReporter,
      source: KtSourceElement? = null,
      collectTypeArguments: Boolean = true,
      isExplicit: Boolean = true,
  ) {
    if (collectTypeArguments) {
      coneKotlinType.forEachType { coneType ->
        val classId = coneType.classId ?: return@forEachType
        if (classId.isLocal) return@forEachType
        context.session.symbolProvider.getClassLikeSymbolByClassId(classId)?.let {
          recordClass(it, context, reporter, source, collectTypeArguments, isExplicit)
        }
      }
    } else {
      coneKotlinType.classId?.let { classId ->
        if (!classId.isLocal) {
          context.session.symbolProvider.getClassLikeSymbolByClassId(classId)?.let {
            recordClass(it, context, reporter, source, collectTypeArguments, isExplicit)
          }
        }
      }
    }
  }

  /** Records usage of a class symbol and traces generic bounds and supertypes. */
  internal fun recordClass(
      firClass: FirClassLikeSymbol<*>,
      context: CheckerContext,
      reporter: DiagnosticReporter,
      source: KtSourceElement? = null,
      collectTypeArguments: Boolean = true,
      isExplicit: Boolean = true,
  ) {
    val classId = firClass.classId
    if (!seenClasses.add(classId to isExplicit)) {
      return
    }

    if (isExplicit) {
      firClass.sourceElement?.binaryClass()?.let {
        checkAndReportViolations(it, classId, context, reporter, source)
      }
    }

    if (firClass is FirClassSymbol<*>) {
      firClass.resolvedSuperTypeRefs.forEach {
        // set `isExplicit = true` for transitively resolved supertypes during inheritance.
        // During class/interface inheritance, the compiler requires all parent classes/interfaces
        // to be present on the compilation classpath. We must explicitly enforce strict deps
        // checks on them to prevent transitive classpath leakage.
        recordTypeRef(it, context, reporter, source, collectTypeArguments, true)
      }
      if (collectTypeArguments) {
        firClass.typeParameterSymbols
            .flatMap { it.resolvedBounds }
            .forEach {
              recordTypeRef(it, context, reporter, source, collectTypeArguments, isExplicit)
            }
      }
    }
  }

  internal fun recordClass(
      binaryClass: String,
      context: CheckerContext,
      reporter: DiagnosticReporter,
      source: KtSourceElement? = null,
  ) {
    checkAndReportViolations(binaryClass, null, context, reporter, source)
  }

  /** Validates the jar path against the allowed dependencies list. */
  private fun checkAndReportViolations(
      path: String,
      classId: ClassId?,
      context: CheckerContext,
      reporter: DiagnosticReporter,
      source: KtSourceElement?,
  ) {
    val bangIndex = path.indexOf("!/")
    if (bangIndex == -1) return

    val jarPath = path.substringBefore("!/").removePrefix("jar:file:")
    val relJarPath =
        java.nio.file.Paths.get("")
            .toAbsolutePath()
            .relativize(java.nio.file.Paths.get(jarPath).toAbsolutePath())
            .toString()

    if (exemptJars.contains(relJarPath)) return
    if (!allowedJars.contains(relJarPath)) {
      val missingClassName = classId?.asSingleFqName()?.asString() ?: path.substringAfter("!/")
      val msg =
          "\n** Strict Dependencies Violation **\nUses class '$missingClassName' from $relJarPath, which is not a direct dependency. Please add to your build dependencies.\n"

      val severity =
          if (isErrorMode) CompilerMessageSeverity.ERROR else CompilerMessageSeverity.WARNING
      messageCollector.report(severity, msg)
    }
  }
}

/** Reflection cache for internal compiler classes tracking file origins. */
private object RefCache {
  val vbseClass: Class<*>? by lazy {
    runCatching { Class.forName("org.jetbrains.kotlin.fir.java.VirtualFileBasedSourceElement") }
        .getOrNull()
  }
  val vbseGetVirtualFileMethod by lazy {
    vbseClass?.runCatching { getMethod("getVirtualFile") }?.getOrNull()
  }
  val jbseClass: Class<*>? by lazy {
    runCatching { Class.forName("org.jetbrains.kotlin.fir.java.JavaBinarySourceElement") }
        .getOrNull()
  }
  val jbseGetJavaClassMethod by lazy {
    jbseClass?.runCatching { getMethod("getJavaClass") }?.getOrNull()
  }
}

/**
 * Extension function that extracts the physical file path (JAR or .class) for a symbol's source
 * declaration.
 *
 * Uses both standard compiler APIs and reflection-based workarounds (via [RefCache]) to ensure we
 * can always trace a class back to its originating JAR in the AOSP build.
 */
internal fun SourceElement.binaryClass(): String? =
    if (this is KotlinJvmBinarySourceElement) {
      binaryClass.location
    } else if (this is JvmPackagePartSource) {
      this.knownJvmBinaryClass?.location
    } else if (RefCache.vbseClass != null && RefCache.vbseClass!!.isInstance(this)) {
      val virtualFile: Any? = RefCache.vbseGetVirtualFileMethod!!.invoke(this)
      virtualFile?.javaClass?.getMethod("getPath")?.invoke(virtualFile) as? String
    } else if (RefCache.jbseClass != null && RefCache.jbseClass!!.isInstance(this)) {
      val jClass: Any? = RefCache.jbseGetJavaClassMethod!!.invoke(this)
      val virtualFile: Any? = jClass?.javaClass?.getMethod("getVirtualFile")?.invoke(jClass)
      virtualFile?.javaClass?.getMethod("getPath")?.invoke(virtualFile) as? String
    } else {
      null
    }

/** Extracts the binary path from a deserialized container source. */
internal fun DeserializedContainerSource.binaryClass(): String? =
    when (this) {
      is JvmPackagePartSource -> this.knownJvmBinaryClass?.location
      is KotlinJvmBinarySourceElement -> binaryClass.location
      else -> null
    }
