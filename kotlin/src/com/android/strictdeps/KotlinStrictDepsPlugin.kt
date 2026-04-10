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

@file:OptIn(
    org.jetbrains.kotlin.compiler.plugin.ExperimentalCompilerApi::class,
    org.jetbrains.kotlin.DeprecatedForRemovalCompilerApi::class,
)

package com.android.strictdeps

import com.google.auto.service.AutoService
import java.io.File
import org.jetbrains.kotlin.cli.common.messages.MessageCollector
import org.jetbrains.kotlin.compiler.plugin.AbstractCliOption
import org.jetbrains.kotlin.compiler.plugin.CliOption
import org.jetbrains.kotlin.compiler.plugin.CommandLineProcessor
import org.jetbrains.kotlin.compiler.plugin.CompilerPluginRegistrar
import org.jetbrains.kotlin.compiler.plugin.ExperimentalCompilerApi
import org.jetbrains.kotlin.config.CommonConfigurationKeys
import org.jetbrains.kotlin.config.CompilerConfiguration
import org.jetbrains.kotlin.config.CompilerConfigurationKey
import org.jetbrains.kotlin.fir.FirSession
import org.jetbrains.kotlin.fir.analysis.checkers.declaration.DeclarationCheckers
import org.jetbrains.kotlin.fir.analysis.checkers.expression.ExpressionCheckers
import org.jetbrains.kotlin.fir.analysis.extensions.FirAdditionalCheckersExtension
import org.jetbrains.kotlin.fir.extensions.FirExtensionRegistrar
import org.jetbrains.kotlin.fir.extensions.FirExtensionRegistrarAdapter

const val KOTLIN_STRICT_DEPS_PLUGIN_ID = "com.android.strictdeps"
const val RSP_OPTION_NAME = "rsp"
const val LEVEL_OPTION_NAME = "level"
const val EXEMPT_OPTION_NAME = "exempt"

val RSP_FILE_KEY = CompilerConfigurationKey.create<String>(RSP_OPTION_NAME)
val LEVEL_KEY = CompilerConfigurationKey.create<String>(LEVEL_OPTION_NAME)
val EXEMPT_FILE_KEY = CompilerConfigurationKey.create<String>(EXEMPT_OPTION_NAME)

@OptIn(ExperimentalCompilerApi::class)
@AutoService(CommandLineProcessor::class)
class KotlinStrictDepsCommandLineProcessor : CommandLineProcessor {
  override val pluginId: String = KOTLIN_STRICT_DEPS_PLUGIN_ID
  override val pluginOptions: Collection<AbstractCliOption> =
      listOf(
          CliOption(
              RSP_OPTION_NAME,
              "<path>",
              "Missing .rsp file",
              required = true,
          ),
          CliOption(
              LEVEL_OPTION_NAME,
              "<level>",
              "Enforcement level (warn, error).",
              required = false,
          ),
          CliOption(
              EXEMPT_OPTION_NAME,
              "<path>",
              "Exempt JARs file",
              required = false,
          ),
      )

  override fun processOption(
      option: AbstractCliOption,
      value: String,
      configuration: CompilerConfiguration,
  ) {
    when (option.optionName) {
      RSP_OPTION_NAME -> configuration.put(RSP_FILE_KEY, value)
      LEVEL_OPTION_NAME -> configuration.put(LEVEL_KEY, value)
      EXEMPT_OPTION_NAME -> configuration.put(EXEMPT_FILE_KEY, value)
      else ->
          throw IllegalArgumentException(
              "[KotlinStrictDeps] Unexpected config option ${option.optionName}"
          )
    }
  }
}

@OptIn(ExperimentalCompilerApi::class)
@AutoService(CompilerPluginRegistrar::class)
class KotlinStrictDepsRegistrar : CompilerPluginRegistrar() {
  override val supportsK2: Boolean = true

  override fun ExtensionStorage.registerExtensions(configuration: CompilerConfiguration) {
    val rspFile =
        configuration.get(RSP_FILE_KEY)
            ?: throw IllegalArgumentException("[KotlinStrictDeps] Missing .rsp file")
    val level = configuration.get(LEVEL_KEY) ?: "error"
    val isErrorMode = level != "warn"

    // The .rsp file contains the list of allowed dependencies for StrictDeps verification.
    // Soong automatically populates this file to include:
    // 1. Explicit Direct Dependencies: JARs from modules declared in static_libs/libs.
    // 2. Platform/SDK Libraries: JARs from the boot classpath or system modules,
    //    so developers don't need to explicitly declare standard runtime libraries.
    // 3. Auto-generated Resources: The module's own R.jar for resource bindings.
    // 4. Host JDK Libraries: For host modules, paths within ANDROID_JAVA_HOME
    //    (including lib/modules) to allow standard library symbols.
    val directDepsPaths = File(rspFile).readLines().map { it.trim() }.toSet()

    // The exemptions file contains a list of paths to bypass checking.
    // This allows us to silence noise for trusted platform-level libraries that Soong
    // provides automatically without demanding explicit dependencies in every module
    // (e.g., androidx.annotation.jar).
    val exemptFile = configuration.get(EXEMPT_FILE_KEY)
    val exemptJarsPaths =
        if (exemptFile != null) {
          File(exemptFile).readLines().map { it.trim() }.toSet()
        } else {
          emptySet()
        }
    val messageCollector =
        configuration.get(CommonConfigurationKeys.MESSAGE_COLLECTOR_KEY, MessageCollector.NONE)

    FirExtensionRegistrarAdapter.registerExtension(
        StrictDepsFirExtensions(directDepsPaths, exemptJarsPaths, isErrorMode, messageCollector)
    )
  }
}

internal class StrictDepsFirExtensions(
    private val allowedJars: Set<String>,
    private val exemptJars: Set<String>,
    private val isErrorMode: Boolean,
    private val messageCollector: MessageCollector,
) : FirExtensionRegistrar() {
  override fun ExtensionRegistrarContext.configurePlugin() {
    +{ session: FirSession ->
      StrictDepsFirCheckersExtension(
          session,
          allowedJars,
          exemptJars,
          isErrorMode,
          messageCollector,
      )
    }
  }
}

internal class StrictDepsFirCheckersExtension(
    session: FirSession,
    allowedJars: Set<String>,
    exemptJars: Set<String>,
    isErrorMode: Boolean,
    messageCollector: MessageCollector,
) : FirAdditionalCheckersExtension(session) {

  private val classUsageRecorder =
      ClassUsageRecorder(allowedJars, exemptJars, isErrorMode, messageCollector)

  override val declarationCheckers: DeclarationCheckers =
      object : DeclarationCheckers() {
        override val basicDeclarationCheckers = setOf(BasicDeclarationChecker(classUsageRecorder))
        override val fileCheckers = setOf(FileChecker(classUsageRecorder))
        override val classLikeCheckers = setOf(ClassLikeChecker(classUsageRecorder))
        override val functionCheckers = setOf(FunctionChecker(classUsageRecorder))
        override val callableDeclarationCheckers = setOf(CallableChecker(classUsageRecorder))
      }

  override val expressionCheckers: ExpressionCheckers =
      object : ExpressionCheckers() {
        override val qualifiedAccessExpressionCheckers =
            setOf(QualifiedAccessChecker(classUsageRecorder))
        override val resolvedQualifierCheckers = setOf(ResolvedQualifierChecker(classUsageRecorder))
      }
}
