namespace FloatingHotkeyWidget.Models;

/// <summary>
/// Settings for the floating widget
/// </summary>
public class WidgetSettings
{
    public double Opacity { get; set; } = 0.85;
    public double Left { get; set; } = 100;
    public double Top { get; set; } = 100;
    public double Width { get; set; } = 320;
    public double Height { get; set; } = 400;
    public bool IsVisible { get; set; } = true;
    public bool StartWithWindows { get; set; } = false;
    public bool StartMinimized { get; set; } = false;
    public string Theme { get; set; } = "Dark";
}
