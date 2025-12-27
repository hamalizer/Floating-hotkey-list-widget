# Floating Hotkey List Widget

A Windows desktop application that displays a floating, always-on-top widget showing keyboard shortcuts for the currently active application.

## Features

- **Always On Top**: Widget stays visible above all other windows
- **Click-Through Mode**: Toggle to allow clicks to pass through the widget to windows below
- **Active Window Detection**: Automatically detects the focused application and displays relevant hotkeys
- **Adjustable Opacity**: Slide control to set widget transparency (20% - 100%)
- **Draggable & Resizable**: Position and size the widget to your preference
- **Search**: Filter hotkeys by keyword
- **System Tray**: Minimize to tray, access settings via right-click menu
- **Persistent Settings**: Remembers position, size, and opacity between sessions

## Supported Applications

The widget includes built-in hotkey databases for:

- Windows (Global shortcuts)
- File Explorer
- Google Chrome
- Mozilla Firefox
- Microsoft Edge
- Visual Studio Code
- Visual Studio
- Microsoft Word
- Microsoft Excel
- Microsoft PowerPoint
- Notepad
- Notepad++

Custom hotkeys can be added and are stored in `%APPDATA%\FloatingHotkeyWidget\custom_hotkeys.json`.

## Requirements

- Windows 10/11
- .NET 8.0 Runtime (or SDK for building)

## Installation

### Option 1: Build from Source

1. Install [.NET 8.0 SDK](https://dotnet.microsoft.com/download/dotnet/8.0)
2. Clone this repository
3. Build the project:

```bash
cd FloatingHotkeyWidget
dotnet build -c Release
```

4. Run the executable:

```bash
dotnet run
# or
.\bin\Release\net8.0-windows\FloatingHotkeyWidget.exe
```

### Option 2: Publish as Self-Contained

To create a standalone executable that doesn't require .NET to be installed:

```bash
cd FloatingHotkeyWidget
dotnet publish -c Release -r win-x64 --self-contained true -p:PublishSingleFile=true
```

The executable will be in `bin\Release\net8.0-windows\win-x64\publish\`.

## Usage

### Basic Controls

- **Drag**: Click and drag the title bar to move the widget
- **Resize**: Use the grip in the bottom-right corner
- **Search**: Type in the search box to filter hotkeys
- **Opacity**: Use the slider at the bottom to adjust transparency

### Click-Through Mode

Click the pin button (📌) or double-click the title bar to toggle click-through mode:
- **Enabled (🔓)**: Mouse clicks pass through the widget
- **Disabled (📌)**: Widget responds to mouse interactions

### System Tray

The widget minimizes to the system tray. Right-click the tray icon for:
- Show/Hide widget
- Toggle click-through mode
- Open settings
- Exit application

## Configuration

Settings are stored in `%APPDATA%\FloatingHotkeyWidget\settings.json`:

```json
{
  "Opacity": 0.85,
  "Left": 100,
  "Top": 100,
  "Width": 320,
  "Height": 400,
  "IsVisible": true,
  "Theme": "Dark"
}
```

## Adding Custom Hotkeys

Create or edit `%APPDATA%\FloatingHotkeyWidget\custom_hotkeys.json`:

```json
[
  {
    "ProcessName": "myapp",
    "DisplayName": "My Application",
    "Hotkeys": [
      {
        "Keys": "Ctrl + N",
        "Description": "Create new item",
        "Category": "File"
      },
      {
        "Keys": "Ctrl + S",
        "Description": "Save changes",
        "Category": "File"
      }
    ]
  }
]
```

## Project Structure

```
FloatingHotkeyWidget/
├── FloatingHotkeyWidget.sln      # Solution file
├── FloatingHotkeyWidget/
│   ├── FloatingHotkeyWidget.csproj
│   ├── App.xaml                  # Application resources & styles
│   ├── App.xaml.cs
│   ├── MainWindow.xaml           # Main widget UI
│   ├── MainWindow.xaml.cs
│   ├── Models/
│   │   ├── Hotkey.cs             # Hotkey data model
│   │   ├── ApplicationHotkeys.cs # App hotkey collection
│   │   └── WidgetSettings.cs     # Settings model
│   ├── Services/
│   │   ├── ActiveWindowService.cs   # Monitors active window
│   │   ├── HotkeyDatabase.cs        # Hotkey storage & lookup
│   │   ├── SettingsService.cs       # Settings persistence
│   │   └── WindowsApiHelper.cs      # Win32 API interop
│   └── Resources/
│       └── icon.ico              # Application icon (optional)
```

## License

See [LICENSE](LICENSE) file for details.
