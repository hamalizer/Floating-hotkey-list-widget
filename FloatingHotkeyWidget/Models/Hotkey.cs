namespace FloatingHotkeyWidget.Models;

/// <summary>
/// Represents a single keyboard shortcut
/// </summary>
public class Hotkey
{
    public string Keys { get; set; } = string.Empty;
    public string Description { get; set; } = string.Empty;
    public string? Category { get; set; }

    public Hotkey() { }

    public Hotkey(string keys, string description, string? category = null)
    {
        Keys = keys;
        Description = description;
        Category = category;
    }
}
