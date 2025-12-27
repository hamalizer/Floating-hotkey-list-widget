using System.Diagnostics;
using System.Windows.Threading;

namespace FloatingHotkeyWidget.Services;

/// <summary>
/// Service to monitor the currently active window
/// </summary>
public class ActiveWindowService : IDisposable
{
    private readonly DispatcherTimer _timer;
    private string _lastProcessName = string.Empty;
    private string _lastWindowTitle = string.Empty;

    public event EventHandler<ActiveWindowChangedEventArgs>? ActiveWindowChanged;

    public string CurrentProcessName => _lastProcessName;
    public string CurrentWindowTitle => _lastWindowTitle;

    public ActiveWindowService()
    {
        _timer = new DispatcherTimer
        {
            Interval = TimeSpan.FromMilliseconds(250) // Check every 250ms
        };
        _timer.Tick += Timer_Tick;
    }

    public void Start()
    {
        _timer.Start();
        // Immediately check the current window
        CheckActiveWindow();
    }

    public void Stop()
    {
        _timer.Stop();
    }

    private void Timer_Tick(object? sender, EventArgs e)
    {
        CheckActiveWindow();
    }

    private void CheckActiveWindow()
    {
        try
        {
            var hwnd = WindowsApiHelper.GetForegroundWindow();
            if (hwnd == IntPtr.Zero) return;

            WindowsApiHelper.GetWindowThreadProcessId(hwnd, out uint processId);

            if (processId == 0) return;

            using var process = Process.GetProcessById((int)processId);
            var processName = process.ProcessName;
            var windowTitle = WindowsApiHelper.GetWindowTitle(hwnd);

            // Only fire event if the process has changed
            if (processName != _lastProcessName)
            {
                _lastProcessName = processName;
                _lastWindowTitle = windowTitle;

                ActiveWindowChanged?.Invoke(this, new ActiveWindowChangedEventArgs(
                    processName,
                    windowTitle,
                    hwnd
                ));
            }
            else if (windowTitle != _lastWindowTitle)
            {
                _lastWindowTitle = windowTitle;
            }
        }
        catch (Exception)
        {
            // Process may have exited, ignore
        }
    }

    public void Dispose()
    {
        _timer.Stop();
    }
}

public class ActiveWindowChangedEventArgs : EventArgs
{
    public string ProcessName { get; }
    public string WindowTitle { get; }
    public IntPtr WindowHandle { get; }

    public ActiveWindowChangedEventArgs(string processName, string windowTitle, IntPtr windowHandle)
    {
        ProcessName = processName;
        WindowTitle = windowTitle;
        WindowHandle = windowHandle;
    }
}
