using System;
using System.Diagnostics;
using System.IO;
using System.Windows.Forms;

internal static class GuiLauncher
{
    [STAThread]
    private static int Main()
    {
        try
        {
            string root = AppDomain.CurrentDomain.BaseDirectory;
            string powershell = Path.Combine(Environment.SystemDirectory,
                @"WindowsPowerShell\v1.0\powershell.exe");
            var start = new ProcessStartInfo(powershell,
                "-NoProfile -NonInteractive -ExecutionPolicy Bypass -File \"" +
                Path.Combine(root, "Start-Offline.ps1") + "\" -NonInteractive -Wait");
            start.WorkingDirectory = root;
            start.UseShellExecute = false;
            start.CreateNoWindow = true;
            start.RedirectStandardOutput = true;
            start.RedirectStandardError = true;
            using (Process child = Process.Start(start))
            {
                var output = child.StandardOutput.ReadToEndAsync();
                var errors = child.StandardError.ReadToEndAsync();
                child.WaitForExit();
                if (child.ExitCode == 0)
                    return 0;
                string details = (output.Result + "\r\n" + errors.Result).Trim();
                if (details.Length > 3000)
                    details = details.Substring(details.Length - 3000);
                MessageBox.Show("Drive Catalogue could not complete this session. See README.md for setup and diagnostics.\r\n\r\n" +
                    details, "Drive Catalogue", MessageBoxButtons.OK, MessageBoxIcon.Error);
                return child.ExitCode;
            }
        }
        catch (Exception error)
        {
            MessageBox.Show(error.Message, "Drive Catalogue", MessageBoxButtons.OK, MessageBoxIcon.Error);
            return 1;
        }
    }
}
