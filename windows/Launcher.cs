using System;
using System.Diagnostics;
using System.IO;
using System.Drawing;
using System.Threading;
using System.Windows.Forms;

class FracLab {
    static string root = AppDomain.CurrentDomain.BaseDirectory;
    static string home = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "FracLabAnalytics", "Test-0723");
    static string urlFile = Path.Combine(home, "running.url");
    static string stopFile = Path.Combine(home, "stop.request");
    static Process child;
    static NotifyIcon tray;
    static bool stopping, restart;
    static Process Start(bool smoke) {
        var info = new ProcessStartInfo(Path.Combine(root,"python","python.exe"), "-B -u windows/launch.py" + (smoke ? " --smoke" : ""));
        info.UseShellExecute = false;
        info.CreateNoWindow = !smoke;
        info.WorkingDirectory = root;
        return Process.Start(info);
    }
    static void OpenApp() {
        try {
            if (File.Exists(urlFile)) {
                string url = File.ReadAllText(urlFile).Trim();
                Uri u;
                if (Uri.TryCreate(url, UriKind.Absolute, out u) && u.Scheme == "http" && u.Host == "127.0.0.1") Process.Start(url);
            } else if (tray != null) tray.ShowBalloonTip(2000, "FracLab Analytics", "Приложение запускается…", ToolTipIcon.Info);
        } catch (Exception e) { MessageBox.Show(e.Message); }
    }
    static void Begin() {
        File.Delete(stopFile); File.Delete(urlFile);
        stopping = false; child = Start(false);
        tray.Text = "FracLab Analytics — запуск";
    }
    static void Stop(bool again) {
        restart = again; stopping = true;
        File.WriteAllText(stopFile, "stop");
        tray.Text = "FracLab Analytics — остановка";
    }
    static void Shortcut() {
        try {
            Type t = Type.GetTypeFromProgID("WScript.Shell");
            dynamic shell = Activator.CreateInstance(t);
            dynamic link = shell.CreateShortcut(Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory), "FracLab Analytics.lnk"));
            link.TargetPath = Path.Combine(root,"FracLab.exe"); link.WorkingDirectory = root; link.IconLocation = link.TargetPath + ",0"; link.Save();
        } catch (Exception e) { MessageBox.Show(e.Message); }
    }
    [STAThread]
    static int Main(string[] args) {
        bool smoke = args.Length == 1 && args[0] == "--smoke";
        if (smoke) { using (var p = Start(true)) { p.WaitForExit(); return p.ExitCode; } }
        bool first;
        using (var mutex = new Mutex(true, "Local\\FracLabAnalytics-Test-0723", out first)) {
            if (!first) { OpenApp(); return 0; }
            try {
                Directory.CreateDirectory(home);
                Application.EnableVisualStyles();
                using (tray = new NotifyIcon()) {
                    tray.Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath);
                    tray.Visible = true;
                    var menu = new ContextMenuStrip();
                    menu.Items.Add("Открыть приложение", null, (s,e) => OpenApp());
                    menu.Items.Add("Перезапустить", null, (s,e) => Stop(true));
                    menu.Items.Add("Журнал работы", null, (s,e) => Process.Start("notepad.exe", "\"" + Path.Combine(home,"launcher.log") + "\""));
                    menu.Items.Add("Создать ярлык на рабочем столе", null, (s,e) => Shortcut());
                    menu.Items.Add("Завершить работу", null, (s,e) => Stop(false));
                    tray.ContextMenuStrip = menu;
                    tray.DoubleClick += (s,e) => OpenApp();
                    Begin();
                    using (var timer = new System.Windows.Forms.Timer()) {
                        timer.Interval = 500;
                        timer.Tick += (s,e) => {
                            if (child.HasExited) {
                                int code = child.ExitCode; child.Dispose();
                                if (stopping && restart && code == 0) { Begin(); return; }
                                timer.Stop();
                                if (code != 0 || !stopping) MessageBox.Show("Приложение завершилось. Журнал: " + Path.Combine(home,"launcher.log"), "FracLab Analytics");
                                Application.ExitThread();
                            } else if (!stopping && File.Exists(urlFile)) tray.Text = "FracLab Analytics — работает";
                        };
                        timer.Start(); Application.Run();
                    }
                    tray.Visible = false;
                }
                return 0;
            } catch (Exception e) { MessageBox.Show(e.Message,"FracLab Analytics"); return 1; }
        }
    }
}
