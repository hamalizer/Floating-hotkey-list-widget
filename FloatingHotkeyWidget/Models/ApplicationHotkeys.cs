namespace FloatingHotkeyWidget.Models;

/// <summary>
/// Represents a collection of hotkeys for a specific application
/// </summary>
public class ApplicationHotkeys
{
    public string ProcessName { get; set; } = string.Empty;
    public string DisplayName { get; set; } = string.Empty;
    public List<Hotkey> Hotkeys { get; set; } = new();

    public ApplicationHotkeys() { }

    public ApplicationHotkeys(string processName, string displayName, List<Hotkey> hotkeys)
    {
        ProcessName = processName;
        DisplayName = displayName;
        Hotkeys = hotkeys;
    }
}
