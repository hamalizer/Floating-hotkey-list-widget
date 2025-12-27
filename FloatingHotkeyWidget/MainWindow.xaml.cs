using System.ComponentModel;
using System.Windows;
using System.Windows.Input;
using System.Windows.Interop;
using FloatingHotkeyWidget.Models;
using FloatingHotkeyWidget.Services;

namespace FloatingHotkeyWidget;

public partial class MainWindow : Window
{
    private readonly ActiveWindowService _activeWindowService;
    private readonly HotkeyDatabase _hotkeyDatabase;
    private readonly SettingsService _settingsService;
    private ApplicationHotkeys? _currentHotkeys;
    private bool _isClickThrough;
    private bool _isInitialized;

    public MainWindow()
    {
        InitializeComponent();

        _activeWindowService = new ActiveWindowService();
        _hotkeyDatabase = new HotkeyDatabase();
        _settingsService = new SettingsService();

        // Subscribe to active window changes
        _activeWindowService.ActiveWindowChanged += OnActiveWindowChanged;

        // Load settings
        LoadSettings();

        // Set up window
        Loaded += MainWindow_Loaded;
        Closing += MainWindow_Closing;
        LocationChanged += MainWindow_LocationChanged;
        SizeChanged += MainWindow_SizeChanged;
    }

    private void MainWindow_Loaded(object sender, RoutedEventArgs e)
    {
        // Make the window a tool window (doesn't appear in alt-tab)
        var hwnd = new WindowInteropHelper(this).Handle;
        WindowsApiHelper.SetToolWindow(this);

        // Start monitoring active window
        _activeWindowService.Start();

        // Set initial hotkeys (Windows defaults)
        UpdateHotkeys(_hotkeyDatabase.GetHotkeysForProcess("Windows"));

        _isInitialized = true;

        // Apply settings visibility
        if (!_settingsService.Settings.IsVisible)
        {
            Hide();
        }
    }

    private void MainWindow_Closing(object? sender, CancelEventArgs e)
    {
        // Don't actually close, just hide
        e.Cancel = true;
        Hide();
        _settingsService.UpdateVisibility(false);
    }

    private void MainWindow_LocationChanged(object? sender, EventArgs e)
    {
        if (_isInitialized)
        {
            _settingsService.UpdatePosition(Left, Top);
        }
    }

    private void MainWindow_SizeChanged(object sender, SizeChangedEventArgs e)
    {
        if (_isInitialized)
        {
            _settingsService.UpdateSize(Width, Height);
        }
    }

    private void LoadSettings()
    {
        var settings = _settingsService.Settings;
        Left = settings.Left;
        Top = settings.Top;
        Width = settings.Width;
        Height = settings.Height;
        Opacity = settings.Opacity;
        OpacitySlider.Value = settings.Opacity;
        UpdateOpacityText();
    }

    private void OnActiveWindowChanged(object? sender, ActiveWindowChangedEventArgs e)
    {
        // Don't update if the active window is our own widget
        if (e.ProcessName.Equals("FloatingHotkeyWidget", StringComparison.OrdinalIgnoreCase))
        {
            return;
        }

        var hotkeys = _hotkeyDatabase.GetHotkeysForProcess(e.ProcessName);
        UpdateHotkeys(hotkeys);
    }

    private void UpdateHotkeys(ApplicationHotkeys? hotkeys)
    {
        _currentHotkeys = hotkeys;

        Dispatcher.Invoke(() =>
        {
            if (hotkeys != null)
            {
                AppNameText.Text = hotkeys.DisplayName;
                ProcessNameText.Text = $"Process: {hotkeys.ProcessName}";
                FilterAndDisplayHotkeys(SearchBox.Text);
            }
            else
            {
                AppNameText.Text = "No Hotkeys Available";
                ProcessNameText.Text = _activeWindowService.CurrentProcessName;
                HotkeyList.ItemsSource = null;
            }
        });
    }

    private void FilterAndDisplayHotkeys(string filter)
    {
        if (_currentHotkeys == null)
        {
            HotkeyList.ItemsSource = null;
            return;
        }

        var hotkeys = _currentHotkeys.Hotkeys.AsEnumerable();

        if (!string.IsNullOrWhiteSpace(filter))
        {
            var lowerFilter = filter.ToLowerInvariant();
            hotkeys = hotkeys.Where(h =>
                h.Keys.ToLowerInvariant().Contains(lowerFilter) ||
                h.Description.ToLowerInvariant().Contains(lowerFilter) ||
                (h.Category?.ToLowerInvariant().Contains(lowerFilter) ?? false));
        }

        // Group by category
        var grouped = hotkeys
            .GroupBy(h => h.Category ?? "General")
            .OrderBy(g => g.Key)
            .SelectMany(g => g);

        HotkeyList.ItemsSource = grouped.ToList();
    }

    private void SearchBox_TextChanged(object sender, System.Windows.Controls.TextChangedEventArgs e)
    {
        SearchPlaceholder.Visibility = string.IsNullOrEmpty(SearchBox.Text)
            ? Visibility.Visible
            : Visibility.Collapsed;

        FilterAndDisplayHotkeys(SearchBox.Text);
    }

    private void TitleBar_MouseLeftButtonDown(object sender, MouseButtonEventArgs e)
    {
        if (e.ClickCount == 2)
        {
            // Double-click to toggle click-through
            ToggleClickThrough();
        }
        else
        {
            // Single click to drag
            DragMove();
        }
    }

    private void ToggleClickThrough()
    {
        _isClickThrough = !_isClickThrough;
        WindowsApiHelper.SetClickThrough(this, _isClickThrough);
        ClickThroughMenuItem.IsChecked = _isClickThrough;
        PinButton.Content = _isClickThrough ? "🔓" : "📌";
        PinButton.ToolTip = _isClickThrough
            ? "Click-through enabled (click to disable)"
            : "Click-through disabled (click to enable)";
    }

    private void PinButton_Click(object sender, RoutedEventArgs e)
    {
        ToggleClickThrough();
    }

    private void ClickThrough_Click(object sender, RoutedEventArgs e)
    {
        ToggleClickThrough();
    }

    private void OpacitySlider_ValueChanged(object sender, RoutedPropertyChangedEventArgs<double> e)
    {
        if (!_isInitialized) return;

        Opacity = OpacitySlider.Value;
        UpdateOpacityText();
        _settingsService.UpdateOpacity(OpacitySlider.Value);
    }

    private void UpdateOpacityText()
    {
        OpacityText.Text = $"{(int)(OpacitySlider.Value * 100)}%";
    }

    private void Minimize_Click(object sender, RoutedEventArgs e)
    {
        Hide();
        _settingsService.UpdateVisibility(false);
    }

    private void Close_Click(object sender, RoutedEventArgs e)
    {
        Hide();
        _settingsService.UpdateVisibility(false);
    }

    private void ToggleVisibility_Click(object sender, RoutedEventArgs e)
    {
        ToggleVisibility();
    }

    private void ToggleVisibility()
    {
        if (IsVisible)
        {
            Hide();
            _settingsService.UpdateVisibility(false);
        }
        else
        {
            Show();
            _settingsService.UpdateVisibility(true);
        }
    }

    private void Settings_Click(object sender, RoutedEventArgs e)
    {
        // Show the main window if hidden
        if (!IsVisible)
        {
            Show();
            _settingsService.UpdateVisibility(true);
        }

        // Disable click-through so user can interact
        if (_isClickThrough)
        {
            ToggleClickThrough();
        }

        Activate();
    }

    private void Exit_Click(object sender, RoutedEventArgs e)
    {
        _activeWindowService.Stop();
        _activeWindowService.Dispose();
        TrayIcon.Dispose();
        Application.Current.Shutdown();
    }

    protected override void OnSourceInitialized(EventArgs e)
    {
        base.OnSourceInitialized(e);

        // Additional window initialization if needed
    }
}
