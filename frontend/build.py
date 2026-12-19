f=open("build.py","a")
f.write("lines=[]\n")
f.close()

f=open("build.py","a")
f.write("lines.append(\"<!doctype html>\")\n")
f.close()

f=open("build.py","a")
f.write("lines.append(\"<html lang=\"hu\">\")\n")
f.close()

f=open("build.py","a")
f.write("lines.append(\"<head>\")\n")
f.close()

f=open("build.py","a")
f.write("lines.append(\"  <meta charset=\"utf-8\" />\")\n")
f.close()
