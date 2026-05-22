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

import java.io.File
import java.io.FileOutputStream
import java.nio.file.Files
import java.util.zip.ZipEntry
import java.util.zip.ZipOutputStream
import javax.tools.ToolProvider
import org.jetbrains.kotlin.cli.common.messages.CompilerMessageSeverity
import org.jetbrains.kotlin.cli.common.messages.CompilerMessageSourceLocation
import org.jetbrains.kotlin.cli.common.messages.MessageCollector
import org.jetbrains.kotlin.cli.jvm.K2JVMCompiler
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder

class KotlinStrictDepsPluginTest {
  @Rule @JvmField val tempFolder = TemporaryFolder()

  private lateinit var dummyJar: File
  private lateinit var pluginPath: String

  @Before
  fun setUp() {
    // Compile a Java DummyDependency so we can depend on it natively
    // without invoking Kotlin compiler twice
    val compiler = ToolProvider.getSystemJavaCompiler()
    val dummyDir = tempFolder.newFolder("com", "example")
    val dummySource = File(dummyDir, "DummyDependency.java")
    FileOutputStream(dummySource).use { out ->
      out.write("package com.example; public class DummyDependency {}".toByteArray())
    }

    val res =
        compiler.run(null, null, null, "-d", tempFolder.root.absolutePath, dummySource.absolutePath)
    assertEquals("Failed to compile dummy dependency", 0, res.toLong())

    val classFile = File(tempFolder.root, "com/example/DummyDependency.class")
    assertTrue(classFile.exists())

    val absDummyJar = tempFolder.newFile("dummy.jar")
    ZipOutputStream(FileOutputStream(absDummyJar)).use { zos ->
      zos.putNextEntry(ZipEntry("com/example/DummyDependency.class"))
      val bytes = Files.readAllBytes(classFile.toPath())
      zos.write(bytes, 0, bytes.size)
      zos.closeEntry()
    }
    dummyJar = absDummyJar.relativeTo(File("").absoluteFile)

    pluginPath =
        File(KotlinStrictDepsRegistrar::class.java.protectionDomain.codeSource.location.toURI())
            .absolutePath
  }

  class TestMessageCollector : MessageCollector {
    val messages = mutableListOf<String>()
    val severities = mutableListOf<CompilerMessageSeverity>()

    override fun clear() {
      messages.clear()
      severities.clear()
    }

    override fun hasErrors(): Boolean = severities.contains(CompilerMessageSeverity.ERROR)

    override fun report(
        severity: CompilerMessageSeverity,
        message: String,
        location: CompilerMessageSourceLocation?,
    ) {
      messages.add(message)
      severities.add(severity)
    }
  }

  private fun compileWithPlugin(
      sourceCode: String =
          "import com.example.DummyDependency\nclass TestClass { var d: DummyDependency? = null }",
      rspPath: String?,
      level: String = "error",
      exemptionsRspPath: String? = null,
      customClasspath: String? = null,
      outputDir: File? = null,
      sourceFileName: String = "TestClass.kt",
  ): String {
    val sourceFile = tempFolder.newFile(sourceFileName)
    FileOutputStream(sourceFile).use { out -> out.write(sourceCode.toByteArray()) }

    val compiler = K2JVMCompiler()

    // Pass the entire test runner classpath so K2JVMCompiler can find kotlin-stdlib for kotlin.Any
    val runtimeClassPath = System.getProperty("java.class.path")
    val cp = customClasspath ?: "${dummyJar.absolutePath}${File.pathSeparator}$runtimeClassPath"
    val outDir = outputDir ?: tempFolder.newFolder("out")

    val argsList =
        mutableListOf(
            "-Xplugin=$pluginPath",
            "-cp",
            cp,
            "-d",
            outDir.absolutePath,
            "-language-version",
            "2.0",
            "-no-stdlib",
            "-no-reflect",
        )
    if (rspPath != null) {
      argsList.add("-P")
      argsList.add("plugin:com.android.strictdeps:rsp=$rspPath")
    }
    if (exemptionsRspPath != null) {
      argsList.add("-P")
      argsList.add("plugin:com.android.strictdeps:exemptions=$exemptionsRspPath")
    }
    argsList.add("-P")
    argsList.add("plugin:com.android.strictdeps:level=$level")

    argsList.add(sourceFile.absolutePath)
    val args = argsList.toTypedArray()

    val outStream = java.io.ByteArrayOutputStream()
    val errStream = java.io.PrintStream(outStream)

    try {
      compiler.exec(errStream, *args)
      val output = outStream.toString()
      if (output.contains("IllegalArgumentException: Missing .rsp file")) {
        throw IllegalArgumentException("Missing .rsp file")
      }
      return output
    } catch (e: Exception) {
      if (e is IllegalArgumentException && e.message?.contains("Missing .rsp file") == true) {
        throw e
      }
      if (
          e.cause is IllegalArgumentException &&
              e.cause?.message?.contains("Missing .rsp file") == true
      ) {
        throw e.cause!!
      }
      throw e
    }
  }

  @Test
  fun testThrowsExceptionIfRspMissing() {
    try {
      val output = compileWithPlugin(rspPath = null)
      assertTrue(
          "Compilation should have failed with Missing .rsp file. Output: " + output,
          output.contains("Missing .rsp file") || output.contains("error"),
      )
    } catch (e: IllegalArgumentException) {
      assertTrue("Message check failed: " + e.message, e.message!!.contains("Missing .rsp file"))
    } catch (e: Exception) {
      if (
          !e.message!!.contains("Missing .rsp file") &&
              e.cause?.message?.contains("Missing .rsp file") != true
      ) {
        throw e
      }
    }
  }

  @Test
  fun testStrictDepsViolationError() {
    val emptyRsp = tempFolder.newFile("empty.rsp")
    val output = compileWithPlugin(rspPath = emptyRsp.absolutePath)

    val foundViolation =
        output.contains("error:") &&
            output.contains("Strict Dependencies Violation") &&
            output.contains("DummyDependency")

    assertTrue(
        "Expected Strict Dependencies ERROR violation for DummyDependency. Output: " + output,
        foundViolation,
    )
  }

  @Test
  fun testStrictDepsViolationWarningMode() {
    val emptyRsp = tempFolder.newFile("empty2.rsp")
    val output = compileWithPlugin(rspPath = emptyRsp.absolutePath, level = "warn")

    val foundWarning =
        output.contains("warning:") &&
            output.contains("Strict Dependencies Violation") &&
            output.contains("DummyDependency")

    assertTrue(
        "Expected Strict Dependencies WARNING violation for DummyDependency. Output: " + output,
        foundWarning,
    )
  }

  @Test
  fun testStrictDepsAllowed() {
    val populatedRsp = createRspFile("populated.rsp", dummyJar.path)
    val output = compileWithPlugin(rspPath = populatedRsp.absolutePath, level = "error")

    if (output.contains("Strict Dependencies Violation")) {
      fail("Found unexpected violation: " + output)
    }
  }

  @Test
  fun testExemptionsListSuppressesViolation() {
    val emptyRsp = tempFolder.newFile("empty3.rsp")
    val exemptRsp = tempFolder.newFile("exempt.rsp")
    exemptRsp.writeText(dummyJar.path)

    val output =
        compileWithPlugin(
            rspPath = emptyRsp.absolutePath,
            exemptionsRspPath = exemptRsp.absolutePath,
        )

    if (output.contains("Strict Dependencies Violation")) {
      fail("Exemption list failed to suppress violation: " + output)
    }
  }

  @Test
  fun testBasicDeclarationChecker() {
    val emptyRsp = tempFolder.newFile("empty_b.rsp")
    val source =
        "import com.example.DummyDependency\nclass TestClass { val d: DummyDependency? = null }"
    val output = compileWithPlugin(sourceCode = source, rspPath = emptyRsp.absolutePath)
    assertTrue(
        "Expected violation for BasicDeclarationChecker. Output: $output",
        output.contains("error:") && output.contains("Strict Dependencies Violation"),
    )
  }

  @Test
  fun testClassLikeChecker() {
    val emptyRsp = tempFolder.newFile("empty_c.rsp")
    val source = "import com.example.DummyDependency\nopen class TestClass : DummyDependency() {}"
    val output = compileWithPlugin(sourceCode = source, rspPath = emptyRsp.absolutePath)
    assertTrue(
        "Expected violation for ClassLikeChecker. Output: $output",
        output.contains("error:") && output.contains("Strict Dependencies Violation"),
    )
  }

  @Test
  fun testFunctionChecker() {
    val emptyRsp = tempFolder.newFile("empty_f.rsp")
    val source =
        "import com.example.DummyDependency\nclass TestClass { fun foo(d: DummyDependency) {} }"
    val output = compileWithPlugin(sourceCode = source, rspPath = emptyRsp.absolutePath)
    assertTrue(
        "Expected violation for FunctionChecker. Output: $output",
        output.contains("error:") && output.contains("Strict Dependencies Violation"),
    )
  }

  @Test
  fun testCallableChecker() {
    val emptyRsp = tempFolder.newFile("empty_ca.rsp")
    val source =
        "import com.example.DummyDependency\nclass TestClass { fun foo(): DummyDependency? = null }"
    val output = compileWithPlugin(sourceCode = source, rspPath = emptyRsp.absolutePath)
    assertTrue(
        "Expected violation for CallableChecker. Output: $output",
        output.contains("error:") && output.contains("Strict Dependencies Violation"),
    )
  }

  @Test
  fun testQualifiedAccessChecker() {
    val emptyRsp = tempFolder.newFile("empty_qa.rsp")
    val source =
        "import com.example.DummyDependency\nclass TestClass { fun foo() { DummyDependency() } }"
    val output = compileWithPlugin(sourceCode = source, rspPath = emptyRsp.absolutePath)
    assertTrue(
        "Expected violation for QualifiedAccessChecker. Output: $output",
        output.contains("error:") && output.contains("Strict Dependencies Violation"),
    )
  }

  @Test
  fun testResolvedQualifierChecker() {
    val emptyRsp = tempFolder.newFile("empty_rq.rsp")
    val source =
        "import com.example.DummyDependency\nclass TestClass { fun foo() { val x = DummyDependency::class.java } }"
    val output = compileWithPlugin(sourceCode = source, rspPath = emptyRsp.absolutePath)
    assertTrue(
        "Expected violation for ResolvedQualifierChecker. Output: $output",
        output.contains("error:") && output.contains("Strict Dependencies Violation"),
    )
  }

  /**
   * Verifies that calling a method with a default parameter whose type is a transitive dependency
   * (not directly declared) does NOT trigger a strict deps violation.
   *
   * This requires a two-step compilation to isolate the call-site check from the declaration:
   * 1. **Run 1**: Compiles [CompanionLib] (which explicitly names [DummyDependency]) with
   *    [DummyDependency] declared as allowed in [strict_deps.rsp].
   * 2. **Run 2**: Compiles [TestClass] calling `useDefault()`. [DummyDependency] is on the
   *    classpath but **omitted** from [strict_deps.rsp] (transitive leak).
   *
   * Soong classifies the call-site reference as implicit and successfully compiles it with no
   * strict deps violations.
   */
  private fun runDefaultParameterTest(passExplicitParameter: Boolean, expectViolation: Boolean) {
    val suffix = if (passExplicitParameter) "_explicit" else "_implicit"
    // 1. Compile CompanionLib first (depends on dummyJar, allowed)
    val populatedRsp = createRspFile("populated_default$suffix.rsp", dummyJar.path)
    val companionOut = tempFolder.newFolder("companion_out$suffix")
    val companionSource =
        """
        package com.example
        class CompanionLib {
            fun useDefault(d: DummyDependency = DummyDependency()) {}
        }
        """
            .trimIndent()

    compileWithPlugin(
        sourceCode = companionSource,
        rspPath = populatedRsp.absolutePath,
        outputDir = companionOut,
        sourceFileName = "CompanionLib.kt",
    )

    // 2. Compile TestClass (dummyJar is on classpath but not allowed)
    val companionRelPath = companionOut.relativeTo(File("").absoluteFile).path
    val callerRsp = createRspFile("caller_default$suffix.rsp", companionRelPath)

    val callExpression =
        if (passExplicitParameter) {
          "CompanionLib().useDefault(DummyDependency())"
        } else {
          "CompanionLib().useDefault()"
        }

    val callerSource =
        """
        package com.example
        class TestClass {
            fun runTest() {
                $callExpression
            }
        }
        """
            .trimIndent()

    val runtimeClassPath = System.getProperty("java.class.path")
    val cpString =
        "${companionOut.absolutePath}${File.pathSeparator}${dummyJar.absolutePath}${File.pathSeparator}$runtimeClassPath"

    val output =
        compileWithPlugin(
            sourceCode = callerSource,
            rspPath = callerRsp.absolutePath,
            customClasspath = cpString,
        )

    if (expectViolation) {
      assertTrue(
          "Expected Strict Dependencies violation when explicitly passing transitive DummyDependency parameter. Output: $output",
          output.contains("error:") &&
              output.contains("Strict Dependencies Violation") &&
              output.contains("DummyDependency"),
      )
    } else {
      if (output.contains("Strict Dependencies Violation")) {
        fail("Found unexpected violation for default parameter call: " + output)
      }
    }
  }

  @Test
  fun testDefaultParameterTransitiveOmittedAllowed() {
    runDefaultParameterTest(passExplicitParameter = false, expectViolation = false)
  }

  @Test
  fun testDefaultParameterTransitiveOmittedExplicitPassedViolation() {
    runDefaultParameterTest(passExplicitParameter = true, expectViolation = true)
  }

  /**
   * Verifies that inheriting a class/interface whose supertype is a transitive dependency (not
   * directly declared) correctly triggers a strict deps violation.
   * 1. Compile SuperClassLib (DummyDependency is direct and allowed)
   * 2. Compile ClassLib extending SuperClass (SuperClassLib is allowed, but DummyDependency is
   *    omitted)
   */
  @Test
  fun testSuperTypeTransitiveViolation() {
    // 1. Compile SuperClass first (depends on dummyJar, allowed)
    val populatedRsp = createRspFile("populated_super.rsp", dummyJar.path)
    val superClassOut = tempFolder.newFolder("superclass_out")
    val superClassSource =
        """
        package com.example
        open class SuperClass : DummyDependency()
        """
            .trimIndent()

    compileWithPlugin(
        sourceCode = superClassSource,
        rspPath = populatedRsp.absolutePath,
        outputDir = superClassOut,
        sourceFileName = "SuperClass.kt",
    )

    // 2. Compile SubClass extending SuperClass (SuperClassLib is allowed, dummyJar is omitted)
    val superClassRelPath = superClassOut.relativeTo(File("").absoluteFile).path
    val callerRsp = createRspFile("subclass.rsp", superClassRelPath)

    val subClassSource =
        """
        package com.example
        class SubClass : SuperClass()
        """
            .trimIndent()

    val runtimeClassPath = System.getProperty("java.class.path")
    val cpString =
        "${superClassOut.absolutePath}${File.pathSeparator}${dummyJar.absolutePath}${File.pathSeparator}$runtimeClassPath"

    val output =
        compileWithPlugin(
            sourceCode = subClassSource,
            rspPath = callerRsp.absolutePath,
            customClasspath = cpString,
        )

    assertTrue(
        "Expected Strict Dependencies violation for transitive supertype DummyDependency. Output: $output",
        output.contains("error:") &&
            output.contains("Strict Dependencies Violation") &&
            output.contains("DummyDependency"),
    )
  }

  private fun createRspFile(name: String, vararg allowedJars: String): File {
    val rspFile = tempFolder.newFile(name)
    val baseDir = File("").absoluteFile
    val list = allowedJars.toMutableList()
    System.getProperty("java.class.path").split(File.pathSeparatorChar).forEach {
      if (it.endsWith(".jar")) {
        val p = File(it).absoluteFile
        list.add(p.relativeTo(baseDir).path)
      }
    }
    rspFile.writeText(list.joinToString("\n"))
    return rspFile
  }
}
