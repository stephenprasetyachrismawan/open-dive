namespace OpenDive.Core.Input;

public static class KeyMap
{
    public const ushort VkBack = 0x08;
    public const ushort VkTab = 0x09;
    public const ushort VkReturn = 0x0D;
    public const ushort VkShift = 0x10;
    public const ushort VkControl = 0x11;
    public const ushort VkMenu = 0x12; // Alt
    public const ushort VkPause = 0x13;
    public const ushort VkCapital = 0x14;
    public const ushort VkEscape = 0x1B;
    public const ushort VkSpace = 0x20;
    public const ushort VkPrior = 0x21; // PageUp
    public const ushort VkNext = 0x22;  // PageDown
    public const ushort VkEnd = 0x23;
    public const ushort VkHome = 0x24;
    public const ushort VkLeft = 0x25;
    public const ushort VkUp = 0x26;
    public const ushort VkRight = 0x27;
    public const ushort VkDown = 0x28;
    public const ushort VkSnapshot = 0x2C;
    public const ushort VkInsert = 0x2D;
    public const ushort VkDelete = 0x2E;
    public const ushort VkLWin = 0x5B;
    public const ushort VkRWin = 0x5C;

    private static readonly Dictionary<string, ushort> NamedKeys = new(StringComparer.OrdinalIgnoreCase)
    {
        ["ctrl"] = VkControl,
        ["control"] = VkControl,
        ["lctrl"] = 0xA2,
        ["rctrl"] = 0xA3,
        ["alt"] = VkMenu,
        ["option"] = VkMenu,
        ["lalt"] = 0xA4,
        ["ralt"] = 0xA5,
        ["shift"] = VkShift,
        ["lshift"] = 0xA0,
        ["rshift"] = 0xA1,
        ["win"] = VkLWin,
        ["lwin"] = VkLWin,
        ["rwin"] = VkRWin,
        ["super"] = VkLWin,
        ["cmd"] = VkLWin,
        ["meta"] = VkLWin,
        ["enter"] = VkReturn,
        ["return"] = VkReturn,
        ["esc"] = VkEscape,
        ["escape"] = VkEscape,
        ["tab"] = VkTab,
        ["space"] = VkSpace,
        ["backspace"] = VkBack,
        ["back"] = VkBack,
        ["del"] = VkDelete,
        ["delete"] = VkDelete,
        ["ins"] = VkInsert,
        ["insert"] = VkInsert,
        ["home"] = VkHome,
        ["end"] = VkEnd,
        ["pageup"] = VkPrior,
        ["pgup"] = VkPrior,
        ["pagedown"] = VkNext,
        ["pgdn"] = VkNext,
        ["left"] = VkLeft,
        ["up"] = VkUp,
        ["right"] = VkRight,
        ["down"] = VkDown,
        ["capslock"] = VkCapital,
        ["pause"] = VkPause,
        ["printscreen"] = VkSnapshot,
        ["minus"] = 0xBD,
        ["-"] = 0xBD,
        ["plus"] = 0xBB,
        ["="] = 0xBB,
        ["["] = 0xDB,
        ["]"] = 0xDD,
        [","] = 0xBC,
        ["."] = 0xBE,
        ["/"] = 0xBF,
        [";"] = 0xBA,
        ["'"] = 0xDE,
        ["\\"] = 0xDC,
        ["`"] = 0xC0,
    };

    public static bool TryResolveVirtualKey(string token, out ushort vk)
    {
        vk = 0;
        if (string.IsNullOrWhiteSpace(token))
            return false;
        var t = token.Trim();
        if (NamedKeys.TryGetValue(t, out vk))
            return true;

        if (t.Length == 1)
        {
            char c = char.ToUpperInvariant(t[0]);
            if (c is >= 'A' and <= 'Z')
            {
                vk = c;
                return true;
            }
            if (c is >= '0' and <= '9')
            {
                vk = c;
                return true;
            }
        }

        if ((t.StartsWith('f') || t.StartsWith('F')) && int.TryParse(t.AsSpan(1), out int fn) && fn is >= 1 and <= 24)
        {
            vk = (ushort)(0x70 + fn - 1);
            return true;
        }

        return false;
    }

    public static IReadOnlyList<ushort> ResolveChord(IEnumerable<string> keys)
    {
        var result = new List<ushort>();
        foreach (var k in keys)
        {
            if (!TryResolveVirtualKey(k, out var vk))
                throw new ArgumentException($"Unknown Windows key name: {k}");
            result.Add(vk);
        }
        return result;
    }

    public static bool IsModifier(ushort vk) =>
        vk is VkControl or 0xA2 or 0xA3 or VkMenu or 0xA4 or 0xA5 or VkShift or 0xA0 or 0xA1 or VkLWin or VkRWin;
}
