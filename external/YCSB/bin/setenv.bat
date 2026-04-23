@REM Local workspace environment for DataAgentDB integration.
@REM This file is sourced automatically by ycsb.bat.

SET "LOCAL_JAVA_HOME=%YCSB_HOME%\..\..\tools\jdk-21.0.10+7"
SET "LOCAL_MAVEN_HOME=%YCSB_HOME%\..\..\tools\apache-maven-3.9.14"

IF NOT EXIST "%JAVA_HOME%\bin\java.exe" IF EXIST "%LOCAL_JAVA_HOME%\bin\java.exe" SET "JAVA_HOME=%LOCAL_JAVA_HOME%"
IF NOT EXIST "%MAVEN_HOME%\bin\mvn.cmd" IF EXIST "%LOCAL_MAVEN_HOME%\bin\mvn.cmd" SET "MAVEN_HOME=%LOCAL_MAVEN_HOME%"

IF EXIST "%JAVA_HOME%\bin\java.exe" SET "PATH=%JAVA_HOME%\bin;%PATH%"
IF EXIST "%MAVEN_HOME%\bin\mvn.cmd" SET "PATH=%MAVEN_HOME%\bin;%PATH%"
