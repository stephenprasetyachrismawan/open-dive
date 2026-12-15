namespace OpenDive.Core.Settings;

public sealed record BrainLaunchSpec(
    string Executable,
    IReadOnlyList<string> Arguments,
    string WorkingDirectory
);

public static class BrainLaunchResolver
{
    public static BrainLaunchSpec? Resolve(
        string appBaseDir,
        int port = 8765,
        string? providerSpec = null,
        string? deciderSpec = null,
        Func<string, bool>? fileExists = null)
    {
        var exists = fileExists ?? File.Exists;
        var searchRoots = new List<string>();
        var current = new DirectoryInfo(Path.GetFullPath(appBaseDir));
        for (int i = 0; i < 6 && current is not null; i++)
        {
            searchRoots.Add(current.FullName);
            current = current.Parent;
        }

        string? exe = null;
        string workDir = appBaseDir;

        foreach (var root in searchRoots)
        {
            var candidates = new[]
            {
                Path.Combine(root, ".venv", "Scripts", "opendive.exe"),
                Path.Combine(root, ".venv", "bin", "opendive"),
                Path.Combine(root, "brain", ".venv", "Scripts", "opendive.exe"),
                Path.Combine(root, "brain", ".venv", "bin", "opendive"),
            };
            foreach (var c in candidates)
            {
                if (exists(c))
                {
                    exe = c;
                    workDir = root;
                    break;
                }
            }
            if (exe is not null)
                break;
        }

        if (exe is null)
            return null;

        var args = new List<string> { "serve", "--host", "127.0.0.1", "--port", port.ToString() };
        if (!string.IsNullOrWhiteSpace(providerSpec))
        {
            args.Add("--provider");
            args.Add(providerSpec);
        }
        if (!string.IsNullOrWhiteSpace(deciderSpec))
        {
            args.Add("--decider");
            args.Add(deciderSpec);
        }

        return new BrainLaunchSpec(exe, args, workDir);
    }
}
