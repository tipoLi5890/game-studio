// Fixture: a global-namespace type in a plugin whose engine is not Unity. check-csharp skips it.
public class ParcelCounter
{
    public int Count;

    public void Deliver() { Count++; }
}
