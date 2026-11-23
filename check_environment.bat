@echo off
echo STARTING ENVIRONMENT CHECK > "d:\Downloads\ephemeris1\env_check.txt"
where python >> "d:\Downloads\ephemeris1\env_check.txt" 2>&1
where pip >> "d:\Downloads\ephemeris1\env_check.txt" 2>&1
dir "d:\Downloads\ephemeris1\venv\Scripts" >> "d:\Downloads\ephemeris1\env_check.txt" 2>&1
echo RUNNING TEST WRITER >> "d:\Downloads\ephemeris1\env_check.txt"
"d:\Downloads\ephemeris1\venv\Scripts\python.exe" "d:\Downloads\ephemeris1\test_log_writer.py" >> "d:\Downloads\ephemeris1\env_check.txt" 2>&1
echo FINISHED ENVIRONMENT CHECK >> "d:\Downloads\ephemeris1\env_check.txt"
