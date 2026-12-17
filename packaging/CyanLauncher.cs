using System;
using System.Diagnostics;
using System.IO;
using System.Windows.Forms;

class CyanLauncher {
    [STAThread]
    static int Main(string[] args) {
        string folder = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "Programs", "ALMS Ders İzleme");
        string exe = Path.Combine(folder, "ALMS-Ders-Izleme.exe");
        bool check = args.Length == 1 && args[0] == "--test";
        try {
            var info = new ProcessStartInfo(exe, check ? "--tani --sessiz" : "") {
                WorkingDirectory = folder, UseShellExecute = false
            };
            using (var app = Process.Start(info)) {
                if (!check) return 0;
                app.WaitForExit();
                return app.ExitCode;
            }
        } catch (Exception e) {
            if (!check) MessageBox.Show(e.Message, "Cyan Ders Yardımcısı");
            return 1;
        }
    }
}
