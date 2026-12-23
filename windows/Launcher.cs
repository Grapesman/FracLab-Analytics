using System;
using System.Diagnostics;
using System.IO;

class FracLab {
    static int Main(string[] args) {
        string root = AppDomain.CurrentDomain.BaseDirectory;
        bool smoke = args.Length == 1 && args[0] == "--smoke";
        try {
            var start = new ProcessStartInfo(Path.Combine(root,"python","python.exe"),
                "-B -u windows/launch.py" + (smoke ? " --smoke" : ""));
            start.UseShellExecute = false;
            start.WorkingDirectory = root;
            Console.CancelKeyPress += (s,e) => e.Cancel = true;
            using (var p = Process.Start(start)) {
                p.WaitForExit();
                if (p.ExitCode == 0) return 0;
            }
        } catch (Exception e) { Console.Error.WriteLine(e.Message); }
        if (!smoke) { Console.WriteLine("Startup failed. Press Enter to close."); Console.ReadLine(); }
        return 1;
    }
}
