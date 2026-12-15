namespace OpenDive.Core.Coordinates;

public readonly record struct DisplayBounds(
    uint Id,
    int LeftPx,
    int TopPx,
    int WidthPx,
    int HeightPx,
    double Scale = 1.0,
    bool IsPrimary = false
)
{
    public int RightPx => LeftPx + WidthPx;
    public int BottomPx => TopPx + HeightPx;
    public double WidthDip => WidthPx / Math.Max(0.25, Scale);
    public double HeightDip => HeightPx / Math.Max(0.25, Scale);
    public double LeftDip => LeftPx / Math.Max(0.25, Scale);
    public double TopDip => TopPx / Math.Max(0.25, Scale);
}

public readonly record struct VirtualDesktopBounds(int LeftPx, int TopPx, int WidthPx, int HeightPx)
{
    public int RightPx => LeftPx + WidthPx;
    public int BottomPx => TopPx + HeightPx;
}
