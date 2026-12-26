using System;
using System.Runtime.InteropServices;
class TtsPlay {
  [DllImport("winmm.dll", CharSet = CharSet.Unicode)]
  static extern bool PlaySound(string pszSound, IntPtr hmod, uint fdwSound);
  static int Main(string[] args) {
    if (args.Length < 1) return 1;
    int ms = args.Length > 1 ? int.Parse(args[1]) : 8000;
    PlaySound(args[0], IntPtr.Zero, 0x00020000 | 0x00000002 | 0x00000001);
    System.Threading.Thread.Sleep(ms);
    return 0;
  }
}
