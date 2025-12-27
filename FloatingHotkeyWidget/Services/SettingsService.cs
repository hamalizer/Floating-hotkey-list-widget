using FloatingHotkeyWidget.Models;
using Newtonsoft.Json;

namespace FloatingHotkeyWidget.Services;

/// <summary>
/// Service for managing widget settings
/// </summary>
public class SettingsService
{
    private readonly string _settingsPath;
    private WidgetSettings _settings;

    public WidgetSettings Settings => _settings;

    public SettingsService()
    {
        var appData = Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData);
        var appFolder = Path.Combine(appData, "FloatingHotkeyWidget");
        Directory.CreateDirectory(appFolder);
        _settingsPath = Path.Combine(appFolder, "settings.json");

        _settings = LoadSettings();
    }

    private WidgetSettings LoadSettings()
    {
        try
        {
            if (File.Exists(_settingsPath))
            {
                var json = File.ReadAllText(_settingsPath);
                return JsonConvert.DeserializeObject<WidgetSettings>(json) ?? new WidgetSettings();
            }
        }
        catch
        {
            // Return default settings on error
        }

        return new WidgetSettings();
    }

    public void SaveSettings()
    {
        try
        {
            var json = JsonConvert.SerializeObject(_settings, Formatting.Indented);
            File.WriteAllText(_settingsPath, json);
        }
        catch
        {
            // Ignore save errors
        }
    }

    public void UpdateOpacity(double opacity)
    {
        _settings.Opacity = Math.Clamp(opacity, 0.1, 1.0);
        SaveSettings();
    }

    public void UpdatePosition(double left, double top)
    {
        _settings.Left = left;
        _settings.Top = top;
        SaveSettings();
    }

    public void UpdateSize(double width, double height)
    {
        _settings.Width = width;
        _settings.Height = height;
        SaveSettings();
    }

    public void UpdateVisibility(bool isVisible)
    {
        _settings.IsVisible = isVisible;
        SaveSettings();
    }
}
