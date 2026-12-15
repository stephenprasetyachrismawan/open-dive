using System;
using System.Runtime.InteropServices;
using System.Text;

namespace OpenDive.Windows.Native;

/// <summary>
/// Stores and reads API keys from Windows Credential Manager (never plaintext files).
/// </summary>
public static class CredentialVault
{
    private const string Prefix = "OpenDive/";

    public static bool WriteSecret(string name, string secret)
    {
        if (string.IsNullOrWhiteSpace(name))
            return false;

        string target = Prefix + name.Trim();
        byte[] blob = Encoding.Unicode.GetBytes(secret ?? string.Empty);
        IntPtr targetPtr = Marshal.StringToCoTaskMemUni(target);
        IntPtr userPtr = Marshal.StringToCoTaskMemUni("opendive");
        IntPtr blobPtr = Marshal.AllocCoTaskMem(Math.Max(1, blob.Length));
        try
        {
            if (blob.Length > 0)
                Marshal.Copy(blob, 0, blobPtr, blob.Length);

            var cred = new Win32Interop.CREDENTIAL
            {
                Type = Win32Interop.CRED_TYPE_GENERIC,
                TargetName = targetPtr,
                UserName = userPtr,
                CredentialBlobSize = (uint)blob.Length,
                CredentialBlob = blobPtr,
                Persist = Win32Interop.CRED_PERSIST_LOCAL_MACHINE
            };
            return Win32Interop.CredWriteW(ref cred, 0);
        }
        finally
        {
            Marshal.FreeCoTaskMem(targetPtr);
            Marshal.FreeCoTaskMem(userPtr);
            if (blob.Length > 0)
                Marshal.Copy(new byte[blob.Length], 0, blobPtr, blob.Length);
            Marshal.FreeCoTaskMem(blobPtr);
        }
    }

    public static string? ReadSecret(string name)
    {
        if (string.IsNullOrWhiteSpace(name))
            return null;
        string target = Prefix + name.Trim();
        if (!Win32Interop.CredReadW(target, Win32Interop.CRED_TYPE_GENERIC, 0, out IntPtr credPtr))
            return null;
        try
        {
            var cred = Marshal.PtrToStructure<Win32Interop.CREDENTIAL>(credPtr);
            if (cred.CredentialBlobSize == 0 || cred.CredentialBlob == IntPtr.Zero)
                return string.Empty;
            byte[] buf = new byte[cred.CredentialBlobSize];
            Marshal.Copy(cred.CredentialBlob, buf, 0, buf.Length);
            return Encoding.Unicode.GetString(buf);
        }
        finally
        {
            Win32Interop.CredFree(credPtr);
        }
    }

    public static bool DeleteSecret(string name)
    {
        if (string.IsNullOrWhiteSpace(name))
            return false;
        return Win32Interop.CredDeleteW(Prefix + name.Trim(), Win32Interop.CRED_TYPE_GENERIC, 0);
    }
}
