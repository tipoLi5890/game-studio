// PoseRaster2D.cs — the raster under AutoRig2D's pose gate: a posed prefab skinned on the CPU as
// SpriteSkin does (bone localToWorld x bind pose) and drawn one cell per document pixel, layer
// over layer in the renderers' sorting order, each masked by its sprite's alpha. No player loop
// and no GPU is needed.
//
// The composite is the only path. Composite() records, per cell, the frontmost layer drawn there;
// the union (any layer), one layer's visible cells and one layer alone (Own) are read from it, so
// a gate can ask both "is this cell drawn" and "is the iris covered here".
//
// Copy beside AutoRig2D.cs into the same Editor folder.
using System.Collections.Generic;
using System.Linq;
using UnityEngine;
using UnityEngine.Rendering;
using UnityEngine.U2D;
using UnityEngine.U2D.Animation;

namespace UnityDev.Rig2D
{
    public static class PoseRaster2D
    {
        /// <summary>A triangle in document pixels with its texture coordinates.</summary>
        public struct Tri
        {
            public Vector2 a, b, c, ua, ub, uc;
            public Tri(Vector2 a, Vector2 b, Vector2 c, Vector2 ua, Vector2 ub, Vector2 uc) { this.a = a; this.b = b; this.c = c; this.ua = ua; this.ub = ub; this.uc = uc; }
        }

        /// <summary>One renderer's triangles in a pose. `name` is the sprite it shows now.</summary>
        public sealed class Layer
        {
            public string name;
            public int sortingLayer, order;
            public readonly List<Tri> tris = new List<Tri>();
        }

        /// <summary>A pose drawn into a window: `top[cell]` is the index into `layers` (back to
        /// front) of the frontmost layer drawn at that cell, or -1 for background.</summary>
        public sealed class Frame
        {
            public int x0, y0, W, H;
            public List<Layer> layers;
            public int[] top;

            /// <summary>Cells any layer draws.</summary>
            public bool[] Union()
            {
                var on = new bool[top.Length];
                for (int i = 0; i < top.Length; i++) on[i] = top[i] >= 0;
                return on;
            }

            /// <summary>How many cells show that layer (nothing in front of it there).</summary>
            public int Visible(int layer)
            {
                int n = 0;
                for (int i = 0; i < top.Length; i++) if (top[i] == layer) n++;
                return n;
            }
        }

        /// <summary>A SpriteSkin's vertices in world space, skinned as the package does.</summary>
        public static Vector2[] Skin(SpriteSkin sk)
        {
            Sprite s = sk.GetComponent<SpriteRenderer>().sprite;
            // copied at once: each accessor's native view is only valid until the next call
            Vector3[] pos = s.GetVertexAttribute<Vector3>(VertexAttribute.Position).ToArray();
            BoneWeight[] bw = s.GetVertexAttribute<BoneWeight>(VertexAttribute.BlendWeight).ToArray();
            Matrix4x4[] bind = s.GetBindPoses().ToArray();
            Transform[] bones = sk.boneTransforms;
            var m = bones.Select((b, i) => b.localToWorldMatrix * bind[i]).ToArray();
            var w = new Vector2[pos.Length];
            for (int v = 0; v < pos.Length; v++)
            {
                BoneWeight q = bw[v];
                w[v] = q.weight0 * m[q.boneIndex0].MultiplyPoint3x4(pos[v]) + q.weight1 * m[q.boneIndex1].MultiplyPoint3x4(pos[v])
                     + q.weight2 * m[q.boneIndex2].MultiplyPoint3x4(pos[v]) + q.weight3 * m[q.boneIndex3].MultiplyPoint3x4(pos[v]);
            }
            return w;
        }

        /// <summary>The skins as they are posed now, as layers back to front: by sorting layer,
        /// then order in layer, then the order given. doc = world * ppu + offset.</summary>
        public static List<Layer> Layers(IEnumerable<SpriteSkin> skins, float ppu, Vector2 offset)
        {
            var layers = new List<Layer>();
            foreach (SpriteSkin sk in skins)
            {
                var sr = sk.GetComponent<SpriteRenderer>();
                Sprite s = sr.sprite;
                var l = new Layer { name = s.name, sortingLayer = SortingLayer.GetLayerValueFromID(sr.sortingLayerID), order = sr.sortingOrder };
                Vector2[] w = Skin(sk);
                Vector2[] uv = s.GetVertexAttribute<Vector2>(VertexAttribute.TexCoord0).ToArray();
                ushort[] idx = s.GetIndices().ToArray();
                for (int t = 0; t + 2 < idx.Length; t += 3)
                    l.tris.Add(new Tri(w[idx[t]] * ppu + offset, w[idx[t + 1]] * ppu + offset, w[idx[t + 2]] * ppu + offset, uv[idx[t]], uv[idx[t + 1]], uv[idx[t + 2]]));
                layers.Add(l);
            }
            return layers.Select((l, i) => (l, i)).OrderBy(x => x.l.sortingLayer).ThenBy(x => x.l.order).ThenBy(x => x.i).Select(x => x.l).ToList();
        }

        /// <summary>Draws the layers (back to front) into the window. A cell is drawn by a
        /// triangle when its centre lies in it and the texel there is at least half opaque; with
        /// tex null, whatever the texture holds there.</summary>
        public static Frame Composite(List<Layer> layers, Texture2D tex, int x0, int y0, int W, int H)
        {
            var f = new Frame { x0 = x0, y0 = y0, W = W, H = H, layers = layers, top = new int[W * H] };
            for (int i = 0; i < f.top.Length; i++) f.top[i] = -1;
            // front to back: a cell a nearer layer drew is settled
            for (int l = layers.Count - 1; l >= 0; l--) Draw(layers[l].tris, tex, x0, y0, W, H, f.top, l, null);
            return f;
        }

        /// <summary>The cells one layer draws by itself, whatever lies in front of it.</summary>
        public static bool[] Own(Layer layer, Texture2D tex, int x0, int y0, int W, int H)
        {
            var on = new bool[W * H];
            Draw(layer.tris, tex, x0, y0, W, H, null, 0, on);
            return on;
        }

        // marks the cells the triangles draw that are not settled yet: in top (with id), or in on
        static void Draw(List<Tri> tris, Texture2D tex, int x0, int y0, int W, int H, int[] top, int id, bool[] on)
        {
            foreach (Tri tr in tris)
            {
                float den = (tr.b.y - tr.c.y) * (tr.a.x - tr.c.x) + (tr.c.x - tr.b.x) * (tr.a.y - tr.c.y);
                if (Mathf.Abs(den) < 1e-9f) continue;
                int xa = Mathf.Max(0, Mathf.FloorToInt(Mathf.Min(tr.a.x, Mathf.Min(tr.b.x, tr.c.x))) - x0), xb = Mathf.Min(W - 1, Mathf.CeilToInt(Mathf.Max(tr.a.x, Mathf.Max(tr.b.x, tr.c.x))) - x0);
                int ya = Mathf.Max(0, Mathf.FloorToInt(Mathf.Min(tr.a.y, Mathf.Min(tr.b.y, tr.c.y))) - y0), yb = Mathf.Min(H - 1, Mathf.CeilToInt(Mathf.Max(tr.a.y, Mathf.Max(tr.b.y, tr.c.y))) - y0);
                for (int y = ya; y <= yb; y++)
                    for (int x = xa; x <= xb; x++)
                    {
                        if (top != null ? top[y * W + x] >= 0 : on[y * W + x]) continue;
                        float px = x0 + x + 0.5f, py = y0 + y + 0.5f;
                        float l1 = ((tr.b.y - tr.c.y) * (px - tr.c.x) + (tr.c.x - tr.b.x) * (py - tr.c.y)) / den;
                        float l2 = ((tr.c.y - tr.a.y) * (px - tr.c.x) + (tr.a.x - tr.c.x) * (py - tr.c.y)) / den;
                        float l3 = 1f - l1 - l2;
                        if (l1 < -1e-4f || l2 < -1e-4f || l3 < -1e-4f) continue;
                        Vector2 u = l1 * tr.ua + l2 * tr.ub + l3 * tr.uc;
                        if (tex != null && tex.GetPixelBilinear(u.x, u.y).a < 0.5f) continue;
                        if (top != null) top[y * W + x] = id; else on[y * W + x] = true;
                    }
            }
        }

        /// <summary>Background cells a closing (two 3x3 dilations, two erosions) fills.</summary>
        public static int ClosingGain(bool[] on, int W, int H)
        {
            bool[] Step(bool[] a, bool grow)
            {
                var o = new bool[a.Length];
                for (int y = 0; y < H; y++)
                    for (int x = 0; x < W; x++)
                    {
                        bool v = !grow;
                        for (int dy = -1; dy <= 1 && v != grow; dy++)
                            for (int dx = -1; dx <= 1; dx++)
                            {
                                int xx = x + dx, yy = y + dy;
                                bool b = xx >= 0 && yy >= 0 && xx < W && yy < H && a[yy * W + xx];
                                if (b == grow) { v = grow; break; }
                            }
                        o[y * W + x] = v;
                    }
                return o;
            }
            bool[] c = Step(Step(Step(Step(on, true), true), false), false);
            int gain = 0;
            for (int i = 0; i < on.Length; i++) if (c[i] && !on[i]) gain++;
            return gain;
        }

        /// <summary>Share of a disc of that radius (cells) round c that is drawn.</summary>
        public static float DiscCover(bool[] on, int x0, int y0, int W, int H, Vector2 c, float radius)
        {
            int hit = 0, all = 0, rr = Mathf.CeilToInt(radius);
            for (int y = Mathf.FloorToInt(c.y) - rr; y <= Mathf.FloorToInt(c.y) + rr; y++)
                for (int x = Mathf.FloorToInt(c.x) - rr; x <= Mathf.FloorToInt(c.x) + rr; x++)
                {
                    if ((new Vector2(x + 0.5f, y + 0.5f) - c).sqrMagnitude > radius * radius) continue;
                    all++;
                    int cx = x - x0, cy = y - y0;
                    if (cx >= 0 && cy >= 0 && cx < W && cy < H && on[cy * W + cx]) hit++;
                }
            return all == 0 ? 1f : hit / (float)all;
        }

        /// <summary>Background cells the window's edge cannot reach (4-connected): the openings a
        /// shape encloses, such as the eye hole in a layer of eyelids.</summary>
        public static bool[] Enclosed(bool[] on, int W, int H)
        {
            var seen = new bool[on.Length];
            var q = new Queue<int>();
            void Seed(int x, int y) { int i = y * W + x; if (!on[i] && !seen[i]) { seen[i] = true; q.Enqueue(i); } }
            for (int x = 0; x < W; x++) { Seed(x, 0); Seed(x, H - 1); }
            for (int y = 0; y < H; y++) { Seed(0, y); Seed(W - 1, y); }
            while (q.Count > 0)
            {
                int i = q.Dequeue(), x = i % W, y = i / W;
                if (x > 0) Seed(x - 1, y);
                if (x < W - 1) Seed(x + 1, y);
                if (y > 0) Seed(x, y - 1);
                if (y < H - 1) Seed(x, y + 1);
            }
            var enclosed = new bool[on.Length];
            for (int i = 0; i < on.Length; i++) enclosed[i] = !on[i] && !seen[i];
            return enclosed;
        }
    }
}
