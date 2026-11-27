using System;
using System.Diagnostics;
using System.IO;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;
using System.Windows.Forms;

internal static class JgodFlyLauncher
{
    private const int ManagerWidth = 860;
    private const int ManagerHeight = 400;

    [StructLayout(LayoutKind.Sequential)]
    private struct Rect
    {
        public int Left, Top, Right, Bottom;
    }

    [DllImport("user32.dll", CharSet = CharSet.Unicode)]
    private static extern int GetWindowText(IntPtr window, StringBuilder text, int capacity);

    [DllImport("user32.dll")]
    private static extern bool GetWindowRect(IntPtr window, out Rect bounds);

    [DllImport("user32.dll")]
    private static extern bool SetWindowPos(IntPtr window, IntPtr after, int x, int y,
        int width, int height, uint flags);

    [STAThread]
    private static void Main()
    {
        string folder = AppDomain.CurrentDomain.BaseDirectory;
        string core = Path.Combine(folder, "JgodFly.Core.exe");
        string monitor = Path.Combine(folder, "safety-monitor", "JgodFly.VisualMonitor.exe");

        try
        {
            if (!File.Exists(core) || !File.Exists(monitor))
                throw new FileNotFoundException("JgodFly 程序或本地监测器缺失，请重新解压完整安装包。");

            foreach (Process existing in Process.GetProcessesByName("JgodFly.Core"))
            {
                try
                {
                    if (!existing.HasExited && string.Equals(existing.MainModule.FileName, core,
                            StringComparison.OrdinalIgnoreCase))
                    {
                        MessageBox.Show("JgodFly 已在运行，请在当前窗口继续使用。", "JgodFly",
                            MessageBoxButtons.OK, MessageBoxIcon.Information);
                        return;
                    }
                }
                catch (Exception) { }
                finally { existing.Dispose(); }
            }

            // Apply the icon staged while the previous game session was running.
            string pendingCore = Path.Combine(folder, "JgodFly.Core.pending.exe");
            if (File.Exists(pendingCore))
            {
                string backup = Path.Combine(folder,
                    "JgodFly.Core.icon-backup-" + Guid.NewGuid().ToString("N") + ".exe");
                File.Replace(pendingCore, core, backup);
                TryDelete(backup);
            }

            string[] blocked = {
                "api-receiver.detailroi.com", "rule.detailroi.com", "h5data.3edc.cn",
                "s4.cnzz.com", "z3.cnzz.com", "c.cnzz.com", "jic.talkingdata.com"
            };
            for (int i = 0; i < blocked.Length; i++)
                blocked[i] = "MAP " + blocked[i] + " ^NOTFOUND";

            var app = new ProcessStartInfo(core);
            app.WorkingDirectory = folder;
            app.UseShellExecute = false;
            app.EnvironmentVariables["WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS"] =
                "--host-resolver-rules=\"" + string.Join(",", blocked) + "\"";
            Process runningApp = Process.Start(app);
            if (runningApp == null)
                throw new InvalidOperationException("JgodFly 无法启动。");

            try
            {
                var watcher = new ProcessStartInfo(monitor);
                watcher.WorkingDirectory = Path.GetDirectoryName(monitor);
                watcher.Arguments = "--root-pid " + runningApp.Id;
                watcher.UseShellExecute = false;
                watcher.CreateNoWindow = true;
                watcher.WindowStyle = ProcessWindowStyle.Hidden;
                Process.Start(watcher);
            }
            catch
            {
                try { runningApp.Kill(); } catch { }
                throw;
            }

            // Fit the compact manager layout without changing game or console windows.
            try { ResizeManagerWindow(runningApp); } catch (Exception) { }

            // The old binary is only a bootstrap leftover. Windows keeps it locked
            // while an existing session runs, so cleanup may finish on the next launch.
            TryDelete(Path.Combine(folder, "Flyff_爽歪歪飞飞助手_2.0.5.exe"));
            TryDelete(Path.Combine(folder, "Flyff_爽歪歪飞飞助手_2.0.5.before-run-combat-20261120.exe"));
            TryDelete(Path.Combine(folder, "safety-monitor", "flyff-safety-monitor-jgodfly.exe"));
            TryDelete(Path.Combine(folder, "safety-monitor", "flyff-safety-monitor.exe"));
            TryDelete(Path.Combine(folder, "safety-monitor", "JgodFly.Monitor.exe"));
        }
        catch (Exception error)
        {
            MessageBox.Show(error.Message, "JgodFly 启动失败", MessageBoxButtons.OK, MessageBoxIcon.Error);
        }
    }

    private static void ResizeManagerWindow(Process app)
    {
        for (int attempt = 0; attempt < 60; attempt++)
        {
            app.Refresh();
            if (app.HasExited) return;
            IntPtr window = app.MainWindowHandle;
            if (window != IntPtr.Zero)
            {
                var title = new StringBuilder(256);
                GetWindowText(window, title, title.Capacity);
                if (title.ToString().Contains("JgodFly") &&
                    title.ToString().Contains("正式版"))
                {
                    Rect bounds;
                    if (GetWindowRect(window, out bounds))
                    {
                        int width = bounds.Right - bounds.Left;
                        int height = bounds.Bottom - bounds.Top;
                        if (width > ManagerWidth + 15 || height > ManagerHeight + 15)
                        {
                            int x = bounds.Left + (width - ManagerWidth) / 2;
                            int y = bounds.Top + (height - ManagerHeight) / 2;
                            SetWindowPos(window, IntPtr.Zero, x, y,
                                ManagerWidth, ManagerHeight, 0x0014);
                        }
                    }
                    return;
                }
            }
            Thread.Sleep(150);
        }
    }

    private static void TryDelete(string file)
    {
        try { if (File.Exists(file)) File.Delete(file); }
        catch (IOException) { }
        catch (UnauthorizedAccessException) { }
    }
}
