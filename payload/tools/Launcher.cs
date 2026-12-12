using System;
using System.Diagnostics;
using System.IO;
using System.Windows.Forms;

static class Launcher
{
    [STAThread]
    static void Main()
    {
        string d = AppDomain.CurrentDomain.BaseDirectory;
        string py = Path.Combine(d, "runtime", "venv", "Scripts", "Lumen Engine.exe");
        if (!File.Exists(py))
            py = Path.Combine(d, "runtime", "venv", "Scripts", "pythonw.exe");
        string main = Path.Combine(d, "engine", "main.py");
        if (!File.Exists(py) || !File.Exists(main))
        {
            MessageBox.Show("Lumen Engine dosyalari eksik. Lutfen kurulumu tekrar calistirin.", "Lumen Engine",
                MessageBoxButtons.OK, MessageBoxIcon.Error);
            return;
        }
        ProcessStartInfo psi = new ProcessStartInfo(py, "\"" + main + "\"");
        psi.WorkingDirectory = d;
        psi.UseShellExecute = false;
        psi.CreateNoWindow = true;
        Process.Start(psi);
    }
}
