using System;
using System.CodeDom.Compiler;
using System.IO;
using Microsoft.CSharp;

class LumenBuild
{
    static int Main(string[] a)
    {
        if (a.Length < 2) { Console.WriteLine("kullanim: LumenBuild <scriptsKlasoru> <cikis.dll>"); return 2; }
        string[] files = Directory.GetFiles(a[0], "*.cs", SearchOption.AllDirectories);
        if (files.Length == 0) { Console.WriteLine("C# dosyasi yok"); return 0; }
        CSharpCodeProvider p = new CSharpCodeProvider();
        CompilerParameters cp = new CompilerParameters();
        cp.GenerateExecutable = false;
        cp.OutputAssembly = a[1];
        cp.ReferencedAssemblies.Add("System.dll");
        cp.ReferencedAssemblies.Add("System.Core.dll");
        CompilerResults r = p.CompileAssemblyFromFile(cp, files);
        foreach (CompilerError e in r.Errors)
        {
            Console.WriteLine(Path.GetFileName(e.FileName) + "(" + e.Line + "," + e.Column + "): " +
                (e.IsWarning ? "warning " : "error ") + e.ErrorNumber + ": " + e.ErrorText);
        }
        return r.Errors.HasErrors ? 1 : 0;
    }
}
