using FloatingHotkeyWidget.Models;
using Newtonsoft.Json;

namespace FloatingHotkeyWidget.Services;

/// <summary>
/// Database of hotkeys for various applications
/// </summary>
public class HotkeyDatabase
{
    private readonly Dictionary<string, ApplicationHotkeys> _database = new(StringComparer.OrdinalIgnoreCase);
    private readonly string _customHotkeysPath;

    public HotkeyDatabase()
    {
        var appData = Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData);
        var appFolder = Path.Combine(appData, "FloatingHotkeyWidget");
        Directory.CreateDirectory(appFolder);
        _customHotkeysPath = Path.Combine(appFolder, "custom_hotkeys.json");

        InitializeDefaultHotkeys();
        LoadCustomHotkeys();
    }

    public ApplicationHotkeys? GetHotkeysForProcess(string processName)
    {
        // Try exact match first
        if (_database.TryGetValue(processName, out var hotkeys))
        {
            return hotkeys;
        }

        // Try partial match for common variations
        foreach (var entry in _database)
        {
            if (processName.Contains(entry.Key, StringComparison.OrdinalIgnoreCase) ||
                entry.Key.Contains(processName, StringComparison.OrdinalIgnoreCase))
            {
                return entry.Value;
            }
        }

        // Return Windows defaults if no specific app found
        return _database.GetValueOrDefault("Windows");
    }

    public void SaveCustomHotkeys(ApplicationHotkeys hotkeys)
    {
        _database[hotkeys.ProcessName] = hotkeys;
        SaveCustomHotkeysToFile();
    }

    private void SaveCustomHotkeysToFile()
    {
        var customHotkeys = _database.Values
            .Where(h => !IsDefaultApp(h.ProcessName))
            .ToList();

        var json = JsonConvert.SerializeObject(customHotkeys, Formatting.Indented);
        File.WriteAllText(_customHotkeysPath, json);
    }

    private void LoadCustomHotkeys()
    {
        if (!File.Exists(_customHotkeysPath)) return;

        try
        {
            var json = File.ReadAllText(_customHotkeysPath);
            var customHotkeys = JsonConvert.DeserializeObject<List<ApplicationHotkeys>>(json);

            if (customHotkeys != null)
            {
                foreach (var hotkey in customHotkeys)
                {
                    _database[hotkey.ProcessName] = hotkey;
                }
            }
        }
        catch
        {
            // Ignore corrupt files
        }
    }

    private bool IsDefaultApp(string processName)
    {
        return processName switch
        {
            "Windows" => true,
            "explorer" => true,
            "chrome" => true,
            "firefox" => true,
            "msedge" => true,
            "Code" => true,
            "devenv" => true,
            "WINWORD" => true,
            "EXCEL" => true,
            "POWERPNT" => true,
            "notepad" => true,
            "notepad++" => true,
            _ => false
        };
    }

    private void InitializeDefaultHotkeys()
    {
        // Windows Global Hotkeys
        _database["Windows"] = new ApplicationHotkeys("Windows", "Windows (Global)", new List<Hotkey>
        {
            new("Win + D", "Show desktop", "Windows"),
            new("Win + E", "Open File Explorer", "Windows"),
            new("Win + L", "Lock screen", "Windows"),
            new("Win + Tab", "Task view", "Windows"),
            new("Win + I", "Open Settings", "Windows"),
            new("Win + S", "Search", "Windows"),
            new("Win + V", "Clipboard history", "Windows"),
            new("Win + Shift + S", "Screenshot (snip)", "Windows"),
            new("Alt + Tab", "Switch windows", "Windows"),
            new("Alt + F4", "Close window", "Windows"),
            new("Ctrl + C", "Copy", "General"),
            new("Ctrl + V", "Paste", "General"),
            new("Ctrl + X", "Cut", "General"),
            new("Ctrl + Z", "Undo", "General"),
            new("Ctrl + Y", "Redo", "General"),
            new("Ctrl + A", "Select all", "General"),
            new("Ctrl + S", "Save", "General"),
            new("Ctrl + F", "Find", "General"),
            new("Ctrl + P", "Print", "General"),
            new("F2", "Rename", "General"),
            new("F5", "Refresh", "General"),
        });

        // File Explorer
        _database["explorer"] = new ApplicationHotkeys("explorer", "File Explorer", new List<Hotkey>
        {
            new("Ctrl + N", "New window", "Navigation"),
            new("Ctrl + W", "Close window", "Navigation"),
            new("Ctrl + Shift + N", "New folder", "Files"),
            new("Alt + Up", "Go up one level", "Navigation"),
            new("Alt + Left", "Go back", "Navigation"),
            new("Alt + Right", "Go forward", "Navigation"),
            new("Alt + Enter", "Properties", "Files"),
            new("F2", "Rename", "Files"),
            new("F4", "Address bar", "Navigation"),
            new("F11", "Fullscreen", "View"),
            new("Ctrl + E", "Search box", "Navigation"),
            new("Ctrl + Shift + E", "Expand to current folder", "Navigation"),
            new("Delete", "Delete to Recycle Bin", "Files"),
            new("Shift + Delete", "Permanent delete", "Files"),
        });

        // Google Chrome
        _database["chrome"] = new ApplicationHotkeys("chrome", "Google Chrome", new List<Hotkey>
        {
            new("Ctrl + T", "New tab", "Tabs"),
            new("Ctrl + W", "Close tab", "Tabs"),
            new("Ctrl + Shift + T", "Reopen closed tab", "Tabs"),
            new("Ctrl + Tab", "Next tab", "Tabs"),
            new("Ctrl + Shift + Tab", "Previous tab", "Tabs"),
            new("Ctrl + 1-8", "Switch to tab 1-8", "Tabs"),
            new("Ctrl + 9", "Switch to last tab", "Tabs"),
            new("Ctrl + N", "New window", "Windows"),
            new("Ctrl + Shift + N", "New incognito window", "Windows"),
            new("Ctrl + L", "Focus address bar", "Navigation"),
            new("Ctrl + R", "Reload", "Navigation"),
            new("Ctrl + Shift + R", "Hard reload", "Navigation"),
            new("Ctrl + D", "Bookmark page", "Bookmarks"),
            new("Ctrl + Shift + B", "Toggle bookmarks bar", "Bookmarks"),
            new("Ctrl + H", "History", "Navigation"),
            new("Ctrl + J", "Downloads", "Navigation"),
            new("Ctrl + Shift + Delete", "Clear browsing data", "Settings"),
            new("F12", "Developer tools", "Developer"),
            new("Ctrl + Shift + I", "Developer tools", "Developer"),
            new("Ctrl + U", "View source", "Developer"),
        });

        // Firefox
        _database["firefox"] = new ApplicationHotkeys("firefox", "Mozilla Firefox", new List<Hotkey>
        {
            new("Ctrl + T", "New tab", "Tabs"),
            new("Ctrl + W", "Close tab", "Tabs"),
            new("Ctrl + Shift + T", "Reopen closed tab", "Tabs"),
            new("Ctrl + Tab", "Next tab", "Tabs"),
            new("Ctrl + Shift + Tab", "Previous tab", "Tabs"),
            new("Ctrl + N", "New window", "Windows"),
            new("Ctrl + Shift + P", "New private window", "Windows"),
            new("Ctrl + L", "Focus address bar", "Navigation"),
            new("Ctrl + R", "Reload", "Navigation"),
            new("Ctrl + Shift + R", "Hard reload", "Navigation"),
            new("Ctrl + D", "Bookmark page", "Bookmarks"),
            new("Ctrl + B", "Bookmarks sidebar", "Bookmarks"),
            new("Ctrl + H", "History sidebar", "Navigation"),
            new("Ctrl + J", "Downloads", "Navigation"),
            new("F12", "Developer tools", "Developer"),
            new("Ctrl + Shift + I", "Developer tools", "Developer"),
            new("Ctrl + U", "View source", "Developer"),
        });

        // Microsoft Edge
        _database["msedge"] = new ApplicationHotkeys("msedge", "Microsoft Edge", new List<Hotkey>
        {
            new("Ctrl + T", "New tab", "Tabs"),
            new("Ctrl + W", "Close tab", "Tabs"),
            new("Ctrl + Shift + T", "Reopen closed tab", "Tabs"),
            new("Ctrl + Tab", "Next tab", "Tabs"),
            new("Ctrl + N", "New window", "Windows"),
            new("Ctrl + Shift + N", "New InPrivate window", "Windows"),
            new("Ctrl + L", "Focus address bar", "Navigation"),
            new("Ctrl + R", "Reload", "Navigation"),
            new("Ctrl + D", "Bookmark page", "Bookmarks"),
            new("Ctrl + Shift + B", "Toggle favorites bar", "Bookmarks"),
            new("Ctrl + H", "History", "Navigation"),
            new("Ctrl + J", "Downloads", "Navigation"),
            new("F12", "Developer tools", "Developer"),
            new("Ctrl + Shift + I", "Developer tools", "Developer"),
        });

        // Visual Studio Code
        _database["Code"] = new ApplicationHotkeys("Code", "Visual Studio Code", new List<Hotkey>
        {
            new("Ctrl + P", "Quick open file", "Navigation"),
            new("Ctrl + Shift + P", "Command palette", "Navigation"),
            new("Ctrl + Shift + E", "Explorer", "Panels"),
            new("Ctrl + Shift + F", "Search in files", "Search"),
            new("Ctrl + Shift + G", "Source control", "Panels"),
            new("Ctrl + Shift + X", "Extensions", "Panels"),
            new("Ctrl + `", "Toggle terminal", "Terminal"),
            new("Ctrl + B", "Toggle sidebar", "View"),
            new("Ctrl + J", "Toggle panel", "View"),
            new("Ctrl + \\", "Split editor", "Editor"),
            new("Ctrl + W", "Close editor", "Editor"),
            new("Ctrl + Tab", "Switch editor", "Editor"),
            new("Ctrl + G", "Go to line", "Navigation"),
            new("Ctrl + D", "Select word / next occurrence", "Selection"),
            new("Ctrl + Shift + L", "Select all occurrences", "Selection"),
            new("Alt + Up/Down", "Move line up/down", "Editing"),
            new("Shift + Alt + Up/Down", "Copy line up/down", "Editing"),
            new("Ctrl + Shift + K", "Delete line", "Editing"),
            new("Ctrl + /", "Toggle comment", "Editing"),
            new("Ctrl + Shift + [", "Fold region", "Editing"),
            new("Ctrl + Shift + ]", "Unfold region", "Editing"),
            new("F2", "Rename symbol", "Refactoring"),
            new("F12", "Go to definition", "Navigation"),
            new("Alt + F12", "Peek definition", "Navigation"),
            new("Shift + F12", "Find all references", "Navigation"),
            new("Ctrl + K Ctrl + S", "Keyboard shortcuts", "Settings"),
        });

        // Visual Studio
        _database["devenv"] = new ApplicationHotkeys("devenv", "Visual Studio", new List<Hotkey>
        {
            new("Ctrl + Q", "Quick launch", "Navigation"),
            new("Ctrl + ,", "Go to all", "Navigation"),
            new("Ctrl + T", "Go to all", "Navigation"),
            new("Ctrl + -", "Navigate back", "Navigation"),
            new("Ctrl + Shift + -", "Navigate forward", "Navigation"),
            new("F12", "Go to definition", "Navigation"),
            new("Alt + F12", "Peek definition", "Navigation"),
            new("Ctrl + F12", "Go to implementation", "Navigation"),
            new("Shift + F12", "Find all references", "Navigation"),
            new("Ctrl + Shift + F", "Find in files", "Search"),
            new("Ctrl + Shift + H", "Replace in files", "Search"),
            new("Ctrl + M, Ctrl + O", "Collapse to definitions", "Editor"),
            new("Ctrl + M, Ctrl + L", "Toggle all outlining", "Editor"),
            new("Ctrl + K, Ctrl + C", "Comment selection", "Editing"),
            new("Ctrl + K, Ctrl + U", "Uncomment selection", "Editing"),
            new("Ctrl + K, Ctrl + D", "Format document", "Editing"),
            new("F5", "Start debugging", "Debug"),
            new("Ctrl + F5", "Start without debugging", "Debug"),
            new("F9", "Toggle breakpoint", "Debug"),
            new("F10", "Step over", "Debug"),
            new("F11", "Step into", "Debug"),
            new("Shift + F11", "Step out", "Debug"),
            new("Ctrl + Shift + B", "Build solution", "Build"),
        });

        // Microsoft Word
        _database["WINWORD"] = new ApplicationHotkeys("WINWORD", "Microsoft Word", new List<Hotkey>
        {
            new("Ctrl + N", "New document", "File"),
            new("Ctrl + O", "Open document", "File"),
            new("Ctrl + S", "Save", "File"),
            new("Ctrl + Shift + S", "Save as", "File"),
            new("Ctrl + P", "Print", "File"),
            new("Ctrl + B", "Bold", "Formatting"),
            new("Ctrl + I", "Italic", "Formatting"),
            new("Ctrl + U", "Underline", "Formatting"),
            new("Ctrl + E", "Center align", "Formatting"),
            new("Ctrl + L", "Left align", "Formatting"),
            new("Ctrl + R", "Right align", "Formatting"),
            new("Ctrl + J", "Justify", "Formatting"),
            new("Ctrl + 1", "Single spacing", "Formatting"),
            new("Ctrl + 2", "Double spacing", "Formatting"),
            new("Ctrl + Shift + >", "Increase font size", "Formatting"),
            new("Ctrl + Shift + <", "Decrease font size", "Formatting"),
            new("Ctrl + Enter", "Page break", "Insert"),
            new("Ctrl + K", "Insert hyperlink", "Insert"),
            new("F7", "Spelling & grammar", "Review"),
            new("Shift + F7", "Thesaurus", "Review"),
        });

        // Microsoft Excel
        _database["EXCEL"] = new ApplicationHotkeys("EXCEL", "Microsoft Excel", new List<Hotkey>
        {
            new("Ctrl + N", "New workbook", "File"),
            new("Ctrl + O", "Open workbook", "File"),
            new("Ctrl + S", "Save", "File"),
            new("Ctrl + Arrow", "Jump to edge of data", "Navigation"),
            new("Ctrl + Home", "Go to cell A1", "Navigation"),
            new("Ctrl + End", "Go to last cell with data", "Navigation"),
            new("Ctrl + Space", "Select entire column", "Selection"),
            new("Shift + Space", "Select entire row", "Selection"),
            new("Ctrl + Shift + L", "Toggle filters", "Data"),
            new("Alt + =", "AutoSum", "Formulas"),
            new("F2", "Edit cell", "Editing"),
            new("F4", "Toggle absolute reference", "Formulas"),
            new("Ctrl + `", "Show/hide formulas", "View"),
            new("Ctrl + ;", "Insert current date", "Insert"),
            new("Ctrl + Shift + ;", "Insert current time", "Insert"),
            new("Ctrl + D", "Fill down", "Editing"),
            new("Ctrl + R", "Fill right", "Editing"),
            new("Ctrl + Shift + +", "Insert cells", "Editing"),
            new("Ctrl + -", "Delete cells", "Editing"),
            new("Alt + Enter", "New line in cell", "Editing"),
        });

        // Microsoft PowerPoint
        _database["POWERPNT"] = new ApplicationHotkeys("POWERPNT", "Microsoft PowerPoint", new List<Hotkey>
        {
            new("Ctrl + N", "New presentation", "File"),
            new("Ctrl + M", "New slide", "Slides"),
            new("Ctrl + D", "Duplicate slide", "Slides"),
            new("F5", "Start slideshow from beginning", "Slideshow"),
            new("Shift + F5", "Start from current slide", "Slideshow"),
            new("Esc", "End slideshow", "Slideshow"),
            new("B", "Black screen (in slideshow)", "Slideshow"),
            new("W", "White screen (in slideshow)", "Slideshow"),
            new("Ctrl + B", "Bold", "Formatting"),
            new("Ctrl + I", "Italic", "Formatting"),
            new("Ctrl + U", "Underline", "Formatting"),
            new("Ctrl + G", "Group objects", "Objects"),
            new("Ctrl + Shift + G", "Ungroup objects", "Objects"),
            new("Ctrl + [", "Decrease font size", "Formatting"),
            new("Ctrl + ]", "Increase font size", "Formatting"),
        });

        // Notepad
        _database["notepad"] = new ApplicationHotkeys("notepad", "Notepad", new List<Hotkey>
        {
            new("Ctrl + N", "New file", "File"),
            new("Ctrl + O", "Open file", "File"),
            new("Ctrl + S", "Save", "File"),
            new("Ctrl + Shift + S", "Save as", "File"),
            new("Ctrl + G", "Go to line", "Navigation"),
            new("Ctrl + F", "Find", "Search"),
            new("Ctrl + H", "Replace", "Search"),
            new("F3", "Find next", "Search"),
            new("Ctrl + Z", "Undo", "Editing"),
            new("F5", "Insert date/time", "Insert"),
        });

        // Notepad++
        _database["notepad++"] = new ApplicationHotkeys("notepad++", "Notepad++", new List<Hotkey>
        {
            new("Ctrl + N", "New file", "File"),
            new("Ctrl + O", "Open file", "File"),
            new("Ctrl + S", "Save", "File"),
            new("Ctrl + Shift + S", "Save all", "File"),
            new("Ctrl + W", "Close tab", "Tabs"),
            new("Ctrl + Tab", "Next tab", "Tabs"),
            new("Ctrl + Shift + Tab", "Previous tab", "Tabs"),
            new("Ctrl + G", "Go to line", "Navigation"),
            new("Ctrl + F", "Find", "Search"),
            new("Ctrl + H", "Replace", "Search"),
            new("Ctrl + Shift + F", "Find in files", "Search"),
            new("Ctrl + D", "Duplicate line", "Editing"),
            new("Ctrl + L", "Delete line", "Editing"),
            new("Ctrl + T", "Swap lines", "Editing"),
            new("Ctrl + Shift + Up/Down", "Move line up/down", "Editing"),
            new("Ctrl + Q", "Toggle comment", "Editing"),
            new("Alt + Shift + Arrow", "Column selection", "Selection"),
            new("Ctrl + Alt + F", "Fold all", "View"),
            new("Ctrl + Alt + Shift + F", "Unfold all", "View"),
        });
    }

    public IEnumerable<ApplicationHotkeys> GetAllApplications()
    {
        return _database.Values.OrderBy(a => a.DisplayName);
    }
}
