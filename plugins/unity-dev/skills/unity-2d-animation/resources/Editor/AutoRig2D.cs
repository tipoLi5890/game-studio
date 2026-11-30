// AutoRig2D.cs — rigs a layered PSB with no Skinning Editor step: bones from the layer names
// and positions (or a layer splitter's rig.json), a grid mesh and two-bone weights per layer,
// written through the same data providers the Skinning Editor's Apply uses. Then a Sprite
// Library of the swappable face states, and a Prefab Variant with resolvers, RigDriver2D and
// FaceDriver2D (head turn, gaze, blink, lip sync; filled from the rig file's `face` block).
//
// Copy beside Rig2DLayout.cs, PoseRaster2D.cs and SpriteLibraryBuilder.cs into an Editor folder
// whose asmdef references Unity.2D.Animation.Runtime, Unity.2D.Animation.Editor,
// Unity.2D.Psdimporter.Editor, Unity.2D.Sprite.Editor and the runtime assembly holding
// RigDriver2D.cs and FaceDriver2D.cs.
// REQUIRES com.unity.2d.animation and com.unity.2d.psdimporter (13.x/12.x on 6000.3, 14.x/13.x
// on 6000.4).
//
//   Tools/Unity Dev/2D Animation/Auto-Rig Selected PSB     (asks before replacing a hand rig)
//
//   python3 <unity-cli>/scripts/unity_run.py raw P --sentinel "AutoRig2D report" -- -batchmode -quit
//       -executeMethod UnityDev.Rig2D.AutoRig2D.RunFromCommandLine
//       -rig2dPsb Assets/Art/Runner/Runner.psb        one or more, comma separated
//       [-rig2dJson Assets/Art/Runner/rig2d.json]     bones and meshes from the splitter (default:
//                                                     Runner.rig2d.json or rig2d.json beside the
//                                                     PSB; "none": from the layer names only)
//       [-rig2dPpu 512]                               pixels per unit to set on the importer
//       [-rig2dView front|side] [-rig2dFacing right|left]   the variant's run cycle (default:
//                                                     what the rig file says, else front, right)
//       [-rig2dOverwrite]                             replace a rig not written by this tool
//       [-rig2dNormals Art/Runner/normal.png]         a normal map of the whole document, repacked
//                                                     to the importer's atlas and attached as the
//                                                     sprites' _NormalMap (one per PSB, comma separated)
//       [-rig2dReport Logs/autorig2d.json]
//   exits 0 rigged, 2 a gate failed or a hand rig was left alone, 1 usage error, 3 harness error.
//
// Gates (report "problems"): every layer gets bones; every weight sums to 1; every SpriteSkin
// of the generated prefab is Ready; the pose gate (PoseGate) skins the prefab in the standard
// poses and finds no layer pixel left undrawn at rest, no seam opening at a bending joint and
// every limb joint covered. Face gates (FaceGatesFail: problems, or notes only): the same hole
// and joint limits with every face parameter at its ends (the body lean's holes are report
// only); face.iris_inside, the iris stays in
// the eye opening over the gaze sweep; face.closed_hides_iris, closed lids show no iris;
// face.feature_inside, the features stay on the head at the ends of the head turn; face.step
// (report only), the largest vertex move per 1/60 s. Bone GUIDs are a hash of the bone name, so a re-run over a
// repainted file keeps every binding, and a rig whose GUIDs are not ours is a hand rig.
// Renaming a layer makes it a new sprite with no rig: re-run this after any rename.
using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Security.Cryptography;
using System.Text;
using UnityEditor;
using UnityEditor.U2D.Animation;
using UnityEditor.U2D.PSD;
using UnityEditor.U2D.Sprites;
using UnityEngine;
using UnityEngine.Rendering;
using UnityEngine.U2D;
using UnityEngine.U2D.Animation;

namespace UnityDev.Rig2D
{
    public static class AutoRig2D
    {
        const string MenuPath = "Tools/Unity Dev/2D Animation/Auto-Rig Selected PSB";
        // A rig file's mesh must draw this share of the layer's solid pixels (pixel centres inside
        // a triangle); every pixel it leaves out renders as background, a sliver along the edge.
        public const float MinCover = 0.9995f;
        // Pose gate: background cells inside the silhouette, as a share of it. At rest the drawing
        // is the silhouette; in a pose, what a 2-cell closing fills beyond the rest pose's own.
        public const float MaxRestHoles = 0.0005f, MaxPoseHoles = 0.002f;
        // ... and every limb joint keeps this share of a JointDisc-cell disc round it covered
        public const float MinJointCover = 0.97f, JointDisc = 6f;
        // A board (a `board` bone): in every skate pose a planted foot lands within MaxFootMiss of
        // its spot on the deck, nothing sinks more than MaxSink below the ground, the pushing
        // sole is within MaxPushGap of the ground while it pushes, and a riding board stays down
        // (all in character heights).
        public const float MaxFootMiss = 0.01f, MaxSink = 0.006f, MaxPushGap = 0.01f;
        // Face gates. One switch: true puts a failed face.* gate (and a face pose over the hole or
        // joint limits above) in `problems`, false in `notes`.
        public static readonly bool FaceGatesFail = true;
        // Over the gaze sweep, at most this share of an iris's pixels shows outside the eye
        // opening (the eye white, or the hole in the lids); closed lids show none of it; at the
        // ends of the head turn every face layer keeps this share of its pixels on the head.
        public const float MaxIrisOutside = 0.005f, MinFeatureInside = 0.995f;
        static readonly string[] LimbJoints = { "elbow_", "wrist_", "hip_", "knee_", "ankle_" };
        static readonly float[] SkatePush = { 0.2f, 0.32f, 0.45f, 0.57f, 0.72f }, SkateOllie = { 0.2f, 0.3f, 0.5f, 0.66f, 0.8f };

        public sealed class Options
        {
            public string rigJson;            // a rig2d.json path; null: the one beside the PSB if any
                                              // (SiblingRigFile); "none": from the layers only
            public float pixelsPerUnit;       // 0: keep the importer's value
            public RigDriver2D.View? view;    // null: the rig file's view, else front
            public bool? facesRight;          // null: the rig file's facing, else right
            public bool overwrite;            // replace bones another tool or a person wrote
            public bool variant = true;       // write <name>_Rig.prefab when it does not exist
            public string normals;            // a document-sized normal map to attach as _NormalMap
        }

        public sealed class Result
        {
            public string psb, source = "layers", library, variant, normals;
            public int sprites, rigged, badWeights, skins, skinsReady, bones;
            public readonly List<string> parts = new List<string>();
            public readonly List<string> notes = new List<string>();
            public readonly List<string> problems = new List<string>();
            public bool handRig;
            /// <summary>Per standard pose: background cells inside the silhouette (pose gate).</summary>
            public readonly List<(string pose, int holes)> poseHoles = new List<(string, int)>();
            public int silhouette;
            public float jointCover = 1f;
            public string jointWorst = "";
            /// <summary>Per skate pose (a rig with a board): foot miss, sink, push gap, board lift.</summary>
            public readonly List<(string pose, float miss, float sink, float gap, float lift)> contacts = new List<(string, float, float, float, float)>();
            /// <summary>The face: whether the prefab carries a FaceDriver2D, where its block came
            /// from ("rig.json" or "layers"), and the block (pixels).</summary>
            public bool faceDriver;
            public string faceSource = "";
            public float faceHeadW, faceMaxShift;
            public int faceParallax, faceGaze, faceLids;
            /// <summary>Per face pose: background cells opened inside the silhouette; the worst
            /// limb-joint cover over the face poses.</summary>
            public readonly List<(string pose, int holes)> faceHoles = new List<(string, int)>();
            public float faceJointCover = 1f;
            public string faceJointWorst = "";
            /// <summary>face.iris_inside (worst share outside the opening), face.closed_hides_iris
            /// (most iris cells seen through closed lids; -1 not run), face.feature_inside (worst
            /// share on the head), face.step (pixels per 1/60 s). NaN: not run.</summary>
            public float irisOutside = float.NaN, featureInside = float.NaN, faceStep = float.NaN;
            public int closedIris = -1;
            public string irisWorst = "", featureWorst = "";
            public bool Ok => problems.Count == 0;

            static string F(float v, string format) => float.IsNaN(v) ? "null" : v.ToString(format, CultureInfo.InvariantCulture);

            public string ToJson()
            {
                var sb = new StringBuilder("{");
                sb.Append("\"psb\":").Append(Str(psb)).Append(",\"source\":").Append(Str(source))
                  .Append(",\"bones\":").Append(bones).Append(",\"sprites\":").Append(sprites)
                  .Append(",\"rigged\":").Append(rigged).Append(",\"badWeights\":").Append(badWeights)
                  .Append(",\"skins\":").Append(skins).Append(",\"skinsReady\":").Append(skinsReady)
                  .Append(",\"silhouette\":").Append(silhouette)
                  .Append(",\"jointCover\":").Append(jointCover.ToString("0.###", System.Globalization.CultureInfo.InvariantCulture))
                  .Append(",\"jointWorst\":").Append(Str(jointWorst))
                  .Append(",\"poseHoles\":{").Append(string.Join(",", poseHoles.Select(p => Str(p.pose) + ":" + p.holes))).Append('}')
                  .Append(",\"contacts\":{").Append(string.Join(",", contacts.Select(c => Str(c.pose) + ":[" + string.Join(",", new[] { c.miss, c.sink, c.gap, c.lift }.Select(v => float.IsNaN(v) ? "null" : v.ToString("0.####", System.Globalization.CultureInfo.InvariantCulture))) + "]"))).Append('}')
                  .Append(",\"face\":{\"driver\":").Append(faceDriver ? "true" : "false").Append(",\"source\":").Append(Str(faceSource))
                  .Append(",\"headW\":").Append(F(faceHeadW, "0.##")).Append(",\"maxShift\":").Append(F(faceMaxShift, "0.##"))
                  .Append(",\"parallax\":").Append(faceParallax).Append(",\"gaze\":").Append(faceGaze).Append(",\"lids\":").Append(faceLids)
                  .Append(",\"holes\":{").Append(string.Join(",", faceHoles.Select(p => Str(p.pose) + ":" + p.holes))).Append('}')
                  .Append(",\"jointCover\":").Append(F(faceJointCover, "0.###")).Append(",\"jointWorst\":").Append(Str(faceJointWorst))
                  .Append(",\"irisOutside\":").Append(F(irisOutside, "0.####")).Append(",\"irisWorst\":").Append(Str(irisWorst))
                  .Append(",\"closedIris\":").Append(closedIris < 0 ? "null" : closedIris.ToString(CultureInfo.InvariantCulture))
                  .Append(",\"featureInside\":").Append(F(featureInside, "0.####")).Append(",\"featureWorst\":").Append(Str(featureWorst))
                  .Append(",\"step\":").Append(F(faceStep, "0.##")).Append('}')
                  .Append(",\"library\":").Append(Str(library)).Append(",\"variant\":").Append(Str(variant))
                  .Append(",\"normals\":").Append(Str(normals))
                  .Append(",\"parts\":[").Append(string.Join(",", parts.Select(Str))).Append(']')
                  .Append(",\"notes\":[").Append(string.Join(",", notes.Select(Str))).Append(']')
                  .Append(",\"problems\":[").Append(string.Join(",", problems.Select(Str))).Append(']')
                  .Append(",\"ok\":").Append(Ok ? "true" : "false").Append('}');
                return sb.ToString();
            }
        }

        static string Str(string s) => s == null ? "null"
            : "\"" + s.Replace("\\", "\\\\").Replace("\"", "\\\"").Replace("\n", "\\n").Replace("\r", "") + "\"";

        // ------------------------------------------------------------------ entry points

        [MenuItem(MenuPath)]
        static void Menu()
        {
            foreach (string path in Selection.objects.Select(AssetDatabase.GetAssetPath).Where(IsPsb).Distinct())
            {
                var o = new Options();
                if (IsHandRigged(path) && !EditorUtility.DisplayDialog("Auto-Rig",
                        path + " has bones this tool did not write. Replace the whole rig?", "Replace", "Keep"))
                    continue;
                o.overwrite = true;
                Result r = Rig(path, o);
                Debug.Log("AutoRig2D " + r.ToJson());
            }
        }

        [MenuItem(MenuPath, true)]
        static bool MenuValid() => Selection.objects.Select(AssetDatabase.GetAssetPath).Any(IsPsb);

        static bool IsPsb(string p) => AssetImporter.GetAtPath(p) is PSDImporter;

        /// <summary>For -executeMethod. Exits 0 rigged, 2 a gate failed or a hand rig was kept,
        /// 1 usage error, 3 harness error.</summary>
        public static void RunFromCommandLine()
        {
            int code;
            try { code = Run(Environment.GetCommandLineArgs()); }
            catch (Exception e) { Debug.LogError("AutoRig2D: " + e); code = 3; }
            EditorApplication.Exit(code);
        }

        static int Run(string[] args)
        {
            string Arg(string k) { int i = Array.IndexOf(args, k); return i >= 0 && i + 1 < args.Length ? args[i + 1] : null; }
            string psbs = Arg("-rig2dPsb");
            if (string.IsNullOrEmpty(psbs)) { Debug.LogError("AutoRig2D: -rig2dPsb is required"); return 1; }
            var o = new Options { rigJson = Arg("-rig2dJson"), overwrite = Array.IndexOf(args, "-rig2dOverwrite") >= 0 };
            string ppu = Arg("-rig2dPpu"), view = Arg("-rig2dView"), facing = Arg("-rig2dFacing");
            if (facing != null)
            {
                if (facing != "right" && facing != "left") { Debug.LogError("AutoRig2D: -rig2dFacing is right or left"); return 1; }
                o.facesRight = facing == "right";
            }
            if (ppu != null && !float.TryParse(ppu, System.Globalization.NumberStyles.Float, System.Globalization.CultureInfo.InvariantCulture, out o.pixelsPerUnit))
            { Debug.LogError("AutoRig2D: -rig2dPpu takes a number"); return 1; }
            if (view != null)
            {
                if (view == "front") o.view = RigDriver2D.View.Front;
                else if (view == "side") o.view = RigDriver2D.View.Side;
                else { Debug.LogError("AutoRig2D: -rig2dView is front or side"); return 1; }
            }
            string report = Arg("-rig2dReport") ?? "Logs/autorig2d.json";
            var rows = new List<string>();
            int code = 0;
            string[] list = psbs.Split(',').Select(s => s.Trim()).Where(s => s.Length > 0).ToArray();
            string[] normals = (Arg("-rig2dNormals") ?? "").Split(',').Select(s => s.Trim()).Where(s => s.Length > 0).ToArray();
            if (normals.Length > 0 && normals.Length != list.Length) { Debug.LogError("AutoRig2D: -rig2dNormals takes one normal map per PSB"); return 1; }
            for (int k = 0; k < list.Length; k++)
            {
                string psb = list[k];
                if (!IsPsb(psb)) { Debug.LogError("AutoRig2D: not a PSD Importer asset: " + psb); return 1; }
                o.normals = normals.Length > 0 ? normals[k] : null;
                Result r = Rig(psb, o);
                rows.Add(r.ToJson());
                if (!r.Ok) code = 2;
            }
            string dir = Path.GetDirectoryName(report);
            if (!string.IsNullOrEmpty(dir)) Directory.CreateDirectory(dir);
            File.WriteAllText(report, "[" + string.Join(",\n", rows) + "]\n");
            Debug.Log("AutoRig2D report " + report + ": " + string.Join(",", rows));
            return code;
        }

        // ------------------------------------------------------------------ the rig

        public static string StableGuid(string bone)
        {
            using (var md5 = MD5.Create())
                return string.Concat(md5.ComputeHash(Encoding.UTF8.GetBytes("autorig2d-bone/" + bone)).Select(b => b.ToString("x2")));
        }

        static ISpriteEditorDataProvider Provider(string path)
        {
            var factory = new SpriteDataProviderFactories();
            factory.Init();
            var dp = factory.GetSpriteEditorDataProviderFromObject(AssetImporter.GetAtPath(path));
            if (dp == null) throw new InvalidOperationException(path + " has no sprite data provider");
            dp.InitSpriteEditorDataProvider();
            return dp;
        }

        /// <summary>`Runner.rig2d.json` or `rig2d.json` beside the PSB, or null.</summary>
        public static string SiblingRigFile(string psb)
        {
            string a = Path.ChangeExtension(psb, ".rig2d.json"), b = Path.Combine(Path.GetDirectoryName(psb) ?? "", "rig2d.json");
            return File.Exists(a) ? a : File.Exists(b) ? b.Replace('\\', '/') : null;
        }

        /// <summary>True when the file has bones and any of them was not written by this tool.</summary>
        public static bool IsHandRigged(string path)
        {
            var cdp = Provider(path).GetDataProvider<ICharacterDataProvider>();
            if (cdp == null) return false;
            var bones = cdp.GetCharacterData().bones;
            return bones != null && bones.Any(b => b.guid != StableGuid(b.name));
        }

        /// <summary>Rigs one PSB and reports. Writes the importer data, the .spriteLib and (when
        /// missing) the variant; leaves a hand rig alone unless o.overwrite.</summary>
        public static Result Rig(string path, Options o)
        {
            var r = new Result { psb = path };
            var imp = (PSDImporter)AssetImporter.GetAtPath(path);
            bool dirty = false;
            if (!imp.useMosaicMode) { imp.useMosaicMode = true; dirty = true; }
            if (!imp.useCharacterMode) { imp.useCharacterMode = true; dirty = true; }
            if (o.pixelsPerUnit > 0 && Math.Abs(imp.spritePixelsPerUnit - o.pixelsPerUnit) > 1e-3f) { imp.spritePixelsPerUnit = o.pixelsPerUnit; dirty = true; }
            // hidden layers are the swap states a splitter saves hidden (eyes_closed, mouth_open):
            // without this they never become sprites. The setting has no public property.
            var so = new SerializedObject(imp);
            SerializedProperty hidden = so.FindProperty("m_ImportHiddenLayers");
            if (hidden != null && !hidden.boolValue) { hidden.boolValue = true; so.ApplyModifiedPropertiesWithoutUndo(); dirty = true; }
            if (dirty) imp.SaveAndReimport();
            if (!o.overwrite && IsHandRigged(path))
            {
                r.handRig = true;
                r.problems.Add("bones not written by AutoRig2D are present; pass -rig2dOverwrite (or answer Replace) to replace them");
                return r;
            }

            var dp = Provider(path);
            var cdp = dp.GetDataProvider<ICharacterDataProvider>();
            var bdp = dp.GetDataProvider<ISpriteBoneDataProvider>();
            var mdp = dp.GetDataProvider<ISpriteMeshDataProvider>();
            if (cdp == null || bdp == null || mdp == null) { r.problems.Add("not imported as a character (2D Animation missing?)"); return r; }
            CharacterData cd = cdp.GetCharacterData();
            SpriteRect[] rects = dp.GetSpriteRects();
            var layers = ReadLayers(dp, rects, cd);

            // skeleton: rig.json when given, the layer names otherwise
            List<Bone2D> bones;
            Rig2DLayout.FaceRig face = null;
            List<Rig2DLayout.SwayRig> sway = null;
            var given = new Dictionary<string, Part2D>(StringComparer.OrdinalIgnoreCase);
            RigDriver2D.View view = o.view ?? RigDriver2D.View.Front;
            bool facesRight = o.facesRight ?? true;
            string rigFile = o.rigJson ?? SiblingRigFile(path);
            if (rigFile == "none") rigFile = null;
            if (!string.IsNullOrEmpty(rigFile))
            {
                r.notes.Add("rig file: " + rigFile);
                if (!File.Exists(rigFile)) { r.problems.Add("rig file not found: " + rigFile); return r; }
                if (!Rig2DLayout.ReadRigJson(File.ReadAllText(rigFile), out Rig2DLayout.RigFile file, r.problems)) return r;
                bones = file.bones;
                given = file.parts;
                face = file.face;
                sway = file.sway;
                if (o.view == null && file.view == "side") view = RigDriver2D.View.Side;
                if (o.facesRight == null && file.facing == "left") facesRight = false;
                r.source = "rig.json";
            }
            else
            {
                bones = Rig2DLayout.InferBones(layers.Values.ToList(), r.notes);
                if (bones == null) { r.problems.AddRange(r.notes); return r; }
            }
            Rig2DLayout.NormalizeBoneNames(bones, given, layers.Keys, r.notes, face, sway);
            // no face block (an older rig file, or the layers alone): the face bone and any pupil bones
            if (face == null) face = Rig2DLayout.InferFace(layers.Values, bones);
            r.faceSource = face.source;
            r.bones = bones.Count;
            var byName = bones.ToDictionary(b => b.name);
            var index = new Dictionary<string, int>();
            for (int i = 0; i < bones.Count; i++) index[bones[i].name] = i;

            cd.bones = bones.Select((b, i) => MakeBone(b, byName, string.IsNullOrEmpty(b.parent),
                string.IsNullOrEmpty(b.parent) ? -1 : index[b.parent], Vector2.zero, i)).ToArray();
            // Edit the parts the getter returned and hand that array back: the setter stores them
            // reversed and the getter matches them to sprites by id, so a part is never rebuilt.
            CharacterPart[] parts = cd.parts;
            foreach (SpriteRect rect in rects)
            {
                int pi = Array.FindIndex(parts, p => p.spriteId == rect.spriteID.ToString());
                if (pi < 0 || !layers.TryGetValue(rect.name, out Layer2D layer)) { r.notes.Add("no character part for " + rect.name); continue; }
                Part2D part;
                if (given.TryGetValue(rect.name, out part) && part.bones.All(byName.ContainsKey))
                {
                    float cover = Rig2DLayout.Coverage(layer, part);
                    if (cover < MinCover) { r.notes.Add($"{rect.name}: the rig file's mesh covers {cover:P2} of the layer; meshed here instead"); part = null; }
                }
                else part = null;
                if (part == null)
                {
                    part = Rig2DLayout.GridMesh(layer, Rig2DLayout.PartBones(layer, byName));
                    float shortSide = Mathf.Min(layer.rect.width, layer.rect.height);
                    Rig2DLayout.DistanceWeights(part, byName, 0.2f * shortSide);
                }
                Vector2 origin = parts[pi].spritePosition.position, size = parts[pi].spritePosition.size;
                // a sprite's bone list runs parents first; weights follow the reordering
                int[] sub = part.bones.Select(b => index[b]).OrderBy(x => x).ToArray();
                int[] remap = part.bones.Select(b => Array.IndexOf(sub, index[b])).ToArray();
                parts[pi].bones = sub;
                var spriteBones = new List<SpriteBone>();
                for (int k = 0; k < sub.Length; k++)
                {
                    string parent = bones[sub[k]].parent;
                    int parentInSub = string.IsNullOrEmpty(parent) ? -1 : Array.IndexOf(sub, index[parent]);
                    spriteBones.Add(MakeBone(bones[sub[k]], byName, parentInSub < 0, parentInSub, origin, sub[k]));
                }
                bdp.SetBones(rect.spriteID, spriteBones);
                var verts = new Vertex2DMetaData[part.vertices.Length];
                for (int v = 0; v < verts.Length; v++)
                {
                    Vector2 p = part.vertices[v] - origin;
                    verts[v].position = new Vector2(Mathf.Clamp(p.x, 0, size.x), Mathf.Clamp(p.y, 0, size.y));
                    BoneWeight w = part.weights[v];
                    w.boneIndex0 = remap[w.boneIndex0];
                    w.boneIndex1 = remap[w.boneIndex1];
                    verts[v].boneWeight = w;
                }
                mdp.SetVertices(rect.spriteID, verts);
                mdp.SetIndices(rect.spriteID, part.indices);
                mdp.SetEdges(rect.spriteID, Rig2DLayout.BoundaryEdges(part.indices));
                r.parts.Add($"{rect.name}: {string.Join("+", part.bones)} v{verts.Length} t{part.indices.Length / 3}");
            }
            cd.parts = parts;
            cdp.SetCharacterData(cd);
            dp.Apply();
            imp.SaveAndReimport();

            Verify(path, r);
            // every layer the rig file names must have come back as a sprite: an import over the
            // settings of a differently cut file can drop one and still pass the gates above
            var spriteNames = new HashSet<string>(AssetDatabase.LoadAllAssetsAtPath(path).OfType<Sprite>().Select(s => s.name), StringComparer.OrdinalIgnoreCase);
            foreach (string name in given.Keys.Where(n => !spriteNames.Contains(n)))
                r.problems.Add($"layer {name} of the rig file has no sprite: a renamed layer, or a stale import (delete the PSB's .meta and re-run)");
            if (!string.IsNullOrEmpty(o.normals)) r.normals = AttachNormals(path, o.normals, r);
            r.library = BuildLibrary(path, layers.Keys, r);
            if (o.variant) r.variant = BuildVariant(path, r.library, view, facesRight, bones, face, r, sway);
            PoseGate(r.variant ?? path, path, layers, r);
            return r;
        }

        // One SpriteBone, in pixels. A root (asRoot) sits at its document position minus origin
        // with its world angle; any other bone is local to its parent, x along the parent bone.
        // CharacterData passes origin 0 and the skeleton index of the parent; a sprite's own list
        // passes the sprite's document corner, and a bone whose parent is not in the list is a root.
        static SpriteBone MakeBone(Bone2D b, Dictionary<string, Bone2D> byName, bool asRoot, int parentId, Vector2 origin, int colour)
        {
            float Ang(Bone2D x) { Vector2 d = x.tail - x.head; return Mathf.Atan2(d.y, d.x) * Mathf.Rad2Deg; }
            Vector3 pos; Quaternion rot;
            if (asRoot) { pos = b.head - origin; rot = Quaternion.Euler(0, 0, Ang(b)); }
            else
            {
                Bone2D p = byName[b.parent];
                pos = Quaternion.Inverse(Quaternion.Euler(0, 0, Ang(p))) * (Vector3)(b.head - p.head);
                rot = Quaternion.Euler(0, 0, Ang(b) - Ang(p));
            }
            return new SpriteBone
            {
                name = b.name, guid = StableGuid(b.name), position = new Vector3(pos.x, pos.y, 0), rotation = rot,
                length = (b.tail - b.head).magnitude, parentId = asRoot ? -1 : parentId,
                color = Color.HSVToRGB(colour * 0.13f % 1f, 0.7f, 1f)
            };
        }

        // Every layer's alpha, from the importer's readable copy of the packed texture.
        static Dictionary<string, Layer2D> ReadLayers(ISpriteEditorDataProvider dp, SpriteRect[] rects, CharacterData cd)
        {
            var tex = dp.GetDataProvider<ITextureDataProvider>()?.GetReadableTexture2D();
            if (tex == null) throw new InvalidOperationException("no readable texture (run with graphics, not -nographics)");
            Color32[] px = tex.GetPixels32();
            var layers = new Dictionary<string, Layer2D>(StringComparer.Ordinal);
            foreach (SpriteRect rect in rects)
            {
                int pi = Array.FindIndex(cd.parts, p => p.spriteId == rect.spriteID.ToString());
                if (pi < 0) continue;
                RectInt doc = cd.parts[pi].spritePosition;
                float sx = rect.rect.width / Mathf.Max(doc.width, 1), sy = rect.rect.height / Mathf.Max(doc.height, 1);
                var mask = new bool[doc.width * doc.height];
                var solid = new bool[mask.Length];
                for (int y = 0; y < doc.height; y++)
                    for (int x = 0; x < doc.width; x++)
                    {
                        int tx = Mathf.Clamp((int)(rect.rect.x + (x + 0.5f) * sx), 0, tex.width - 1);
                        int ty = Mathf.Clamp((int)(rect.rect.y + (y + 0.5f) * sy), 0, tex.height - 1);
                        byte a = px[ty * tex.width + tx].a;
                        mask[y * doc.width + x] = a > 8;
                        solid[y * doc.width + x] = a >= 128;
                    }
                layers[rect.name] = new Layer2D { name = rect.name, rect = doc, mask = mask, solid = solid };
            }
            return layers;
        }

        // ------------------------------------------------------------------ normal map

        // texels of a layer's own normals written round its atlas rectangle, so sampling at its
        // edge never reads the flat filler; under the importer's padding between two sprites
        const int NormalBleed = 2;

        /// <summary>Repacks a normal map drawn over the whole document (the document's size, y up
        /// once loaded) to the importer's mosaic atlas: each sprite's atlas rectangle gets the
        /// texels of its layer's document rectangle, the rest is a flat normal. Writes
        /// `<name>_Normal.png` beside the PSB, imports it as a normal map and sets it as the
        /// sprites' `_NormalMap` secondary texture. The atlas layout changes with the layers, so
        /// this runs again on every rig. Returns the written path, or null with a problem.</summary>
        public static string AttachNormals(string psb, string normalPng, Result r)
        {
            if (!File.Exists(normalPng)) { r.problems.Add("normal map not found: " + normalPng); return null; }
            var dp = Provider(psb);
            var cdp = dp.GetDataProvider<ICharacterDataProvider>();
            var sdp = dp.GetDataProvider<ISecondaryTextureDataProvider>();
            Texture2D atlas = dp.GetDataProvider<ITextureDataProvider>()?.GetReadableTexture2D();
            if (cdp == null || sdp == null || atlas == null) { r.problems.Add("normal map: the importer gives no character data, secondary textures or readable texture"); return null; }
            CharacterData cd = cdp.GetCharacterData();
            var doc = new Texture2D(2, 2, TextureFormat.RGBA32, false, true);
            var packed = new Texture2D(atlas.width, atlas.height, TextureFormat.RGBA32, false, true);
            string path = Path.ChangeExtension(psb, null) + "_Normal.png";
            try
            {
                if (!doc.LoadImage(File.ReadAllBytes(normalPng)) || doc.width != cd.dimension.x || doc.height != cd.dimension.y)
                {
                    r.problems.Add($"normal map {normalPng} is {doc.width}x{doc.height}; the document is {cd.dimension.x}x{cd.dimension.y}");
                    return null;
                }
                Color32[] src = doc.GetPixels32();
                var px = Enumerable.Repeat(new Color32(128, 128, 255, 255), atlas.width * atlas.height).ToArray();
                foreach (SpriteRect rect in dp.GetSpriteRects())
                {
                    int pi = Array.FindIndex(cd.parts, p => p.spriteId == rect.spriteID.ToString());
                    if (pi < 0) continue;
                    RectInt d = cd.parts[pi].spritePosition;
                    int x0 = Mathf.RoundToInt(rect.rect.x), y0 = Mathf.RoundToInt(rect.rect.y);
                    int w = Mathf.Max(Mathf.RoundToInt(rect.rect.width), 1), h = Mathf.Max(Mathf.RoundToInt(rect.rect.height), 1);
                    for (int y = -NormalBleed; y < h + NormalBleed; y++)
                        for (int x = -NormalBleed; x < w + NormalBleed; x++)
                        {
                            int ax = x0 + x, ay = y0 + y;
                            if (ax < 0 || ay < 0 || ax >= atlas.width || ay >= atlas.height) continue;
                            int dx = d.x + Mathf.Clamp((int)((Mathf.Clamp(x, 0, w - 1) + 0.5f) * d.width / w), 0, Mathf.Max(d.width - 1, 0));
                            int dy = d.y + Mathf.Clamp((int)((Mathf.Clamp(y, 0, h - 1) + 0.5f) * d.height / h), 0, Mathf.Max(d.height - 1, 0));
                            Color32 n = src[Mathf.Clamp(dy, 0, doc.height - 1) * doc.width + Mathf.Clamp(dx, 0, doc.width - 1)];
                            n.a = 255;
                            px[ay * atlas.width + ax] = n;
                        }
                }
                packed.SetPixels32(px);
                File.WriteAllBytes(path, packed.EncodeToPNG());
            }
            finally { UnityEngine.Object.DestroyImmediate(doc); UnityEngine.Object.DestroyImmediate(packed); }
            AssetDatabase.ImportAsset(path, ImportAssetOptions.ForceSynchronousImport);
            if (AssetImporter.GetAtPath(path) is TextureImporter ti)
            {
                ti.textureType = TextureImporterType.NormalMap;
                ti.mipmapEnabled = false;
                ti.npotScale = TextureImporterNPOTScale.None;
                ti.wrapMode = TextureWrapMode.Clamp;
                ti.maxTextureSize = 8192;
                ti.SaveAndReimport();
            }
            var tex = AssetDatabase.LoadAssetAtPath<Texture2D>(path);
            if (tex == null) { r.problems.Add("normal map: " + path + " did not import as a texture"); return null; }
            var list = (sdp.textures ?? new SecondarySpriteTexture[0]).Where(t => t.name != "_NormalMap").ToList();
            list.Add(new SecondarySpriteTexture { name = "_NormalMap", texture = tex });
            sdp.textures = list.ToArray();
            dp.Apply();
            ((PSDImporter)AssetImporter.GetAtPath(psb)).SaveAndReimport();
            r.notes.Add("normal map: " + normalPng + " repacked to " + path + " and attached as _NormalMap");
            return path;
        }

        // ------------------------------------------------------------------ pose gate

        // what a pose is checked for beyond holes and joints
        const int FacePose = 1, GazePose = 2, ClosedPose = 4, AnglePose = 8, LeanPose = 16;

        sealed class Shot
        {
            public string name;
            public int kind;
            public List<PoseRaster2D.Layer> layers;
            public List<(string joint, Vector2 at)> joints;
            public string[] eyes;         // the sprites the eye resolvers show in this pose
        }

        static void FaceFail(Result r, string message) => (FaceGatesFail ? r.problems : r.notes).Add("face gate: " + message);

        // Every face parameter at both ends and its midpoint (rest, the half lids, the half-open
        // mouth), the head turn's corners, the turn with the gaze along it and against it, and
        // the gaze swept under closed lids.
        static List<(string name, FaceDriver2D.Values v, int kind)> FacePoses(FaceDriver2D face, RigDriver2D drv)
        {
            var list = new List<(string, FaceDriver2D.Values, int)>();
            FaceDriver2D.Values V(float ax = 0, float ay = 0, float az = 0, float body = 0, float open = 1, float ex = 0, float ey = 0, float mouth = 0) =>
                new FaceDriver2D.Values { angleX = ax, angleY = ay, angleZ = az, bodyAngleX = body, eyeOpen = open, eyeBallX = ex, eyeBallY = ey, mouthOpenY = mouth };
            string S(float v) => (v > 0 ? "+" : "") + v.ToString("0.#", CultureInfo.InvariantCulture);
            bool gaze = face.gaze != null && face.gaze.Length > 0;
            int closed = drv.HasEyes(drv.closedLabel) ? ClosedPose : 0;
            list.Add(("face.rest", V(), GazePose));
            foreach (float a in new[] { -30f, 30f })
            {
                list.Add(("face.angleX" + S(a), V(ax: a), AnglePose));
                list.Add(("face.angleY" + S(a), V(ay: a), AnglePose));
                foreach (float b in new[] { -30f, 30f }) list.Add(("face.angleX" + S(a) + "Y" + S(b), V(ax: a, ay: b), AnglePose));
                list.Add(("face.angleZ" + S(a), V(az: a), 0));
                list.Add(("face.bodyAngleX" + S(a / 3f), V(body: a / 3f), LeanPose));
            }
            if (gaze)
                foreach (float e in new[] { -1f, 1f })
                {
                    list.Add(("face.eyeBallX" + S(e), V(ex: e), GazePose));
                    list.Add(("face.eyeBallY" + S(e), V(ey: e), GazePose));
                    foreach (float g in new[] { -1f, 1f })
                    {
                        list.Add(("face.eyeBallX" + S(e) + "Y" + S(g), V(ex: e, ey: g), GazePose));
                        list.Add(("face.angleX" + S(30f * e) + ".eyeBallX" + S(g), V(ax: 30f * e, ex: g), GazePose | AnglePose));
                    }
                    list.Add(("face.closed.eyeBallX" + S(e), V(open: 0, ex: e), closed));
                    list.Add(("face.closed.eyeBallY" + S(e), V(open: 0, ey: e), closed));
                }
            list.Add(("face.eyeOpen0", V(open: 0), closed));
            list.Add(("face.eyeOpen0.5", V(open: 0.5f), GazePose));
            if (face.lids != null && face.lids.Length > 0) list.Add(("face.eyeOpen0.6", V(open: 0.6f), GazePose));   // the lids most of the way down
            list.Add(("face.mouthOpenY0.5", V(mouth: 0.5f), 0));
            list.Add(("face.mouthOpenY1", V(mouth: 1f), 0));
            return list;
        }

        /// <summary>The standard poses (front: rest, arm up, head turn, crouch, all three; side:
        /// rest, four phases of the run, and with a held prop the attack drawn back and at the hit) skinned on the CPU as SpriteSkin does (bone
        /// localToWorld x bind pose), rasterised one cell per document pixel, layer over layer,
        /// and masked by each sprite's alpha (PoseRaster2D), so no player loop or GPU is needed.
        /// Counts background cells inside the silhouette: at rest, solid layer pixels no triangle
        /// draws; in a pose, cells a 2-cell closing fills beyond what it fills at rest (a seam that
        /// opens at a bending joint). A prefab with a FaceDriver2D is also posed through the face
        /// parameters (FacePoses) and judged by the face gates; those results are kept apart from
        /// the standard poses' (faceHoles, faceJointCover).</summary>
        public static void PoseGate(string prefabPath, string psb, Dictionary<string, Layer2D> layers, Result r,
                                    params (string name, Action<RigDriver2D> set)[] extra)
        {
            var prefab = AssetDatabase.LoadAssetAtPath<GameObject>(prefabPath);
            Texture2D tex = Provider(psb).GetDataProvider<ITextureDataProvider>()?.GetReadableTexture2D();
            if (prefab == null || tex == null) { r.notes.Add("pose gate skipped: no prefab or readable texture"); return; }
            var inst = (GameObject)PrefabUtility.InstantiatePrefab(prefab);
            try
            {
                var drv = inst.GetComponent<RigDriver2D>() ?? inst.AddComponent<RigDriver2D>();
                drv.Bind();
                var face = inst.GetComponent<FaceDriver2D>();
                if (face != null) face.Bind();
                var skins = inst.GetComponentsInChildren<SpriteSkin>().Where(k => k.GetComponent<SpriteRenderer>().sprite != null).ToArray();
                if (skins.Length == 0) return;
                float ppu = skins[0].GetComponent<SpriteRenderer>().sprite.pixelsPerUnit;
                // world to document pixels, from the rest pose: doc = world * ppu + offset
                Vector2 offset = Vector2.zero; int n = 0;
                foreach (SpriteSkin sk in skins)
                {
                    Sprite s = sk.GetComponent<SpriteRenderer>().sprite;
                    if (!layers.TryGetValue(s.name, out Layer2D l)) continue;
                    Vector2[] w = PoseRaster2D.Skin(sk);
                    Vector3[] pos = s.GetVertexAttribute<Vector3>(VertexAttribute.Position).ToArray();
                    for (int v = 0; v < pos.Length; v++)
                    { offset += (Vector2)l.rect.position + (Vector2)pos[v] * ppu + s.pivot - w[v] * ppu; n++; }
                }
                if (n == 0) { r.notes.Add("pose gate skipped: no sprite matches a layer"); return; }
                offset /= n;
                var poses = new List<(string name, Action set, int kind)>();
                if (drv.view == RigDriver2D.View.Side)
                {
                    poses.Add(("rest", () => { }, 0));
                    for (int q = 0; q < 4; q++) { float t = q * 0.25f * drv.stride; poses.Add(("run" + q, () => drv.RunSide(t), 0)); }
                    // a held prop (prop_<name>_X) attacks: the poke drawn back and at the hit
                    if (layers.Keys.Any(k => k.StartsWith("prop_", StringComparison.OrdinalIgnoreCase) && Rig2DLayout.Side(k) != ""))
                        foreach (float p in new[] { 0.4f, 0.58f }) poses.Add(("attack" + p.ToString("0.00", CultureInfo.InvariantCulture), () => drv.Attack(p * drv.attackPeriod), 0));
                    // a board: riding, the push (off the deck, down by the front foot, the sweep, home)
                    // and the ollie (crouch, pop, top, fall, landing)
                    if (drv.HasBoard)
                    {
                        drv.motion = RigDriver2D.Motion.Idle;
                        poses.Add(("ride", () => { drv.motion = RigDriver2D.Motion.Idle; drv.Evaluate(0.6f); }, 0));
                        foreach (float p in SkatePush) poses.Add(("push" + p.ToString("0.00", CultureInfo.InvariantCulture), () => drv.Push(p * drv.pushPeriod), 0));
                        foreach (float p in SkateOllie) poses.Add(("ollie" + p.ToString("0.00", CultureInfo.InvariantCulture), () => drv.Ollie(p * drv.olliePeriod), 0));
                    }
                }
                else
                    poses.AddRange(new (string, Action, int)[] { ("rest", () => { }, 0), ("armup", drv.PoseArmUp, 0), ("headturn", drv.PoseHeadTurn, 0),
                        ("crouch", drv.PoseCrouch, 0), ("combo", () => { drv.PoseArmUp(); drv.PoseHeadTurn(); drv.PoseCrouch(); }, 0) });
                if (face != null)
                {
                    r.faceDriver = true;
                    r.faceHeadW = face.headWidth; r.faceMaxShift = face.maxShift;
                    r.faceParallax = face.parallax?.Length ?? 0; r.faceGaze = face.gaze?.Length ?? 0; r.faceLids = face.lids?.Length ?? 0;
                    foreach (var (name, v, kind) in FacePoses(face, drv)) poses.Add((name, () => face.Pose(v), kind | FacePose));
                }
                else r.notes.Add("face gates skipped: the prefab has no FaceDriver2D");
                foreach (var (name, set) in extra) poses.Add((name, () => set(drv), 0));
                var shots = new List<Shot>();
                // a joint is a seam only where art hangs on both sides of it: a hidden arm (bones, no
                // layers) or a prop on the forearm alone has nothing there to part
                var weighted = new HashSet<Transform>(skins.SelectMany(k => k.boneTransforms ?? new Transform[0]).Where(t => t != null));
                Transform[] limbJoints = inst.GetComponentsInChildren<Transform>(true)
                    .Where(t => t.GetComponent<SpriteRenderer>() == null && t.parent != null && LimbJoints.Any(j => t.name.StartsWith(j))
                                && weighted.Contains(t) && weighted.Contains(t.parent)).ToArray();
                // where the parent puts each joint: a part pulled off its joint leaves this spot bare
                drv.ResetPose();
                Vector3[] jointRest = limbJoints.Select(t => t.localPosition).ToArray();
                bool faceMoved = false;
                foreach (var (name, set, kind) in poses)
                {
                    // a pose after the face poses starts from the face at rest again
                    if (faceMoved && (kind & FacePose) == 0) { face.Pose(FaceDriver2D.Values.Rest); faceMoved = false; }
                    faceMoved |= (kind & FacePose) != 0;
                    drv.ResetPose(); set();
                    if (drv.HasBoard && (name == "ride" || name.StartsWith("push") || name.StartsWith("ollie")))
                    {
                        r.contacts.Add((name, drv.FootMiss, drv.SinkBelowGround, drv.PushGap, drv.BoardLift));
                        if (drv.FootMiss > MaxFootMiss)
                            r.problems.Add($"pose gate: {name}: a planted foot misses its spot on the board by {drv.FootMiss:0.###} heights (limit {MaxFootMiss}): the leg cannot reach the deck");
                        if (drv.SinkBelowGround > MaxSink)
                            r.problems.Add($"pose gate: {name}: a sole or the board sinks {drv.SinkBelowGround:0.###} heights below the ground (limit {MaxSink})");
                        if (!float.IsNaN(drv.PushGap) && drv.PushGap > MaxPushGap)
                            r.problems.Add($"pose gate: {name}: the pushing foot stays {drv.PushGap:0.###} heights above the ground (limit {MaxPushGap}): it pushes on air");
                        if ((name == "ride" || name.StartsWith("push")) && Mathf.Abs(drv.BoardLift) > MaxSink)
                            r.problems.Add($"pose gate: {name}: the board leaves the ground by {drv.BoardLift:0.###} heights while riding");
                    }
                    shots.Add(new Shot
                    {
                        name = name, kind = kind, layers = PoseRaster2D.Layers(skins, ppu, offset),
                        joints = limbJoints.Select((t, i) => (t.name, (Vector2)t.parent.TransformPoint(jointRest[i]) * ppu + offset)).ToList(),
                        eyes = (drv.eyes ?? new SpriteResolver[0]).Where(e => e).Select(e => e.GetComponent<SpriteRenderer>())
                            .Where(sr => sr && sr.sprite).Select(sr => sr.sprite.name).ToArray()
                    });
                }
                if (face != null) { face.Pose(FaceDriver2D.Values.Rest); r.faceStep = FaceStep(drv, face, skins, ppu); }
                drv.ResetPose();
                // one window for every pose, 4 cells of margin
                Vector2 lo = new Vector2(float.MaxValue, float.MaxValue), hi = -lo;
                foreach (Shot sh in shots) foreach (var l in sh.layers) foreach (var t in l.tris) { lo = Vector2.Min(lo, Vector2.Min(t.a, Vector2.Min(t.b, t.c))); hi = Vector2.Max(hi, Vector2.Max(t.a, Vector2.Max(t.b, t.c))); }
                int x0 = Mathf.FloorToInt(lo.x) - 4, y0 = Mathf.FloorToInt(lo.y) - 4, W = Mathf.CeilToInt(hi.x) + 4 - x0, H = Mathf.CeilToInt(hi.y) + 4 - y0;
                var ideal = new bool[W * H];
                var shown = new HashSet<string>(skins.Select(k => k.GetComponent<SpriteRenderer>().sprite.name));
                foreach (Layer2D l in layers.Values.Where(l => shown.Contains(l.name)))
                    for (int y = 0; y < l.rect.height; y++)
                        for (int x = 0; x < l.rect.width; x++)
                        {
                            int cx = l.rect.x + x - x0, cy = l.rect.y + y - y0;
                            if ((l.solid ?? l.mask)[y * l.rect.width + x] && cx >= 0 && cy >= 0 && cx < W && cy < H) ideal[cy * W + cx] = true;
                        }
                r.silhouette = ideal.Count(b => b);
                int restClosed = 0;
                var fg = new FaceGates();
                foreach (Shot sh in shots)
                {
                    PoseRaster2D.Frame frame = PoseRaster2D.Composite(sh.layers, tex, x0, y0, W, H);
                    bool[] on = frame.Union();
                    bool facePose = (sh.kind & FacePose) != 0;
                    int holes;
                    if (sh.name == "rest")
                    {
                        holes = 0;
                        bool[] drawn = PoseRaster2D.Composite(sh.layers, null, x0, y0, W, H).Union();
                        for (int i = 0; i < on.Length; i++) if (ideal[i] && !drawn[i]) holes++;
                        restClosed = PoseRaster2D.ClosingGain(on, W, H);
                        if (holes > MaxRestHoles * r.silhouette)
                            r.problems.Add($"pose gate: {holes} solid layer pixels at rest are drawn by no triangle (background shows through; limit {MaxRestHoles:P2} of the silhouette)");
                    }
                    else
                    {
                        holes = Mathf.Max(0, PoseRaster2D.ClosingGain(on, W, H) - restClosed);
                        if (holes > MaxPoseHoles * r.silhouette)
                        {
                            // the body lean swings whole limbs: a narrow gap that opens between two
                            // separate parts (a hand or a bag and the hip) reads as a seam here, so
                            // its count is reported and its joints are judged, not its holes
                            if ((sh.kind & LeanPose) != 0)
                                r.notes.Add($"face pose {sh.name} opens {holes} background cells inside the silhouette (over {MaxPoseHoles:P1} of it; report only: the lean moves whole limbs, look at the capture)");
                            else if (facePose) FaceFail(r, $"{sh.name} opens {holes} background cells inside the silhouette (limit {MaxPoseHoles:P1} of it): the layers part where the face moves");
                            else r.problems.Add($"pose gate: {sh.name} opens {holes} background cells inside the silhouette (limit {MaxPoseHoles:P1} of it): a seam at a bending joint");
                        }
                    }
                    (facePose ? r.faceHoles : r.poseHoles).Add((sh.name, holes));
                    // every limb joint stays covered: a disc of JointDisc cells round it
                    foreach (var (joint, at) in sh.joints)
                    {
                        float c = PoseRaster2D.DiscCover(on, x0, y0, W, H, at, JointDisc);
                        if (facePose) { if (c < r.faceJointCover) { r.faceJointCover = c; r.faceJointWorst = sh.name + "/" + joint; } }
                        else if (c < r.jointCover) { r.jointCover = c; r.jointWorst = sh.name + "/" + joint; }
                    }
                    if (facePose) fg.Judge(sh, frame, tex);
                }
                if (r.jointCover < MinJointCover)
                    r.problems.Add($"pose gate: the joint {r.jointWorst} is covered {r.jointCover:P0} (limit {MinJointCover:P0}): the layers part there and background shows");
                if (face != null)
                {
                    if (r.faceJointCover < MinJointCover)
                        FaceFail(r, $"the joint {r.faceJointWorst} is covered {r.faceJointCover:P0} (limit {MinJointCover:P0}): the layers part there and background shows");
                    fg.Report(r);
                }
            }
            finally { UnityEngine.Object.DestroyImmediate(inst); }
        }

        // The face gates, gathered over the face poses.
        sealed class FaceGates
        {
            float _irisOut = -1f, _featureIn = 2f;
            int _closed = -1;
            string _irisWorst = "", _featureWorst = "", _closedWorst = "";
            readonly List<string> _hidden = new List<string>();
            bool _irises;

            static int Count(bool[] a) { int n = 0; foreach (bool b in a) if (b) n++; return n; }

            public void Judge(Shot sh, PoseRaster2D.Frame f, Texture2D tex)
            {
                int cells = f.W * f.H;
                bool[] Own(PoseRaster2D.Layer l) => PoseRaster2D.Own(l, tex, f.x0, f.y0, f.W, f.H);
                var iris = Enumerable.Range(0, sh.layers.Count).Where(i => Rig2DLayout.IsIris(sh.layers[i].name)).ToList();
                if (iris.Count > 0) _irises = true;
                // closed lids: no cell shows an iris
                if ((sh.kind & ClosedPose) != 0)
                    foreach (int i in iris)
                    {
                        int seen = f.Visible(i);
                        if (seen > _closed) { _closed = seen; _closedWorst = sh.name + "/" + sh.layers[i].name; }
                    }
                // the gaze sweep: an iris shows only inside the eye opening, which is its eye white
                // or the hole in the lids the resolvers show now
                if ((sh.kind & GazePose) != 0 && iris.Count > 0)
                {
                    var opening = new bool[cells];
                    foreach (PoseRaster2D.Layer l in sh.layers)
                    {
                        bool[] part = sh.eyes.Contains(l.name) ? PoseRaster2D.Enclosed(Own(l), f.W, f.H)
                            : Rig2DLayout.Lower(l.name).StartsWith("eye_white") ? Own(l) : null;
                        if (part != null) for (int c = 0; c < cells; c++) opening[c] |= part[c];
                    }
                    foreach (int i in iris)
                    {
                        int all = Count(Own(sh.layers[i])), outside = 0, seen = 0;
                        if (all == 0) continue;
                        for (int c = 0; c < cells; c++) if (f.top[c] == i) { seen++; if (!opening[c]) outside++; }
                        float share = outside / (float)all;
                        if (share > _irisOut) { _irisOut = share; _irisWorst = sh.name + "/" + sh.layers[i].name; }
                        if (sh.name == "face.rest" && seen == 0) _hidden.Add(sh.layers[i].name);
                    }
                }
                // the ends of the head turn: every face layer stays on the head
                if ((sh.kind & AnglePose) != 0)
                {
                    bool[] head = null;
                    foreach (PoseRaster2D.Layer l in sh.layers.Where(l => Rig2DLayout.Lower(l.name) == "head"))
                    {
                        bool[] own = Own(l);
                        if (head == null) head = own; else for (int c = 0; c < cells; c++) head[c] |= own[c];
                    }
                    if (head == null) return;
                    foreach (PoseRaster2D.Layer l in sh.layers.Where(l => Rig2DLayout.IsFace(l.name)))
                    {
                        bool[] own = Own(l);
                        int all = 0, inside = 0;
                        for (int c = 0; c < cells; c++) if (own[c]) { all++; if (head[c]) inside++; }
                        if (all == 0) continue;
                        float share = inside / (float)all;
                        if (share < _featureIn) { _featureIn = share; _featureWorst = sh.name + "/" + l.name; }
                    }
                }
            }

            public void Report(Result r)
            {
                if (_irisOut >= 0f)
                {
                    r.irisOutside = _irisOut; r.irisWorst = _irisWorst;
                    if (_irisOut > MaxIrisOutside)
                        FaceFail(r, $"face.iris_inside: {_irisOut:P2} of the iris shows outside the eye opening at {_irisWorst} (limit {MaxIrisOutside:P1}): the gaze travel in the face block is too long for this eye");
                    foreach (string name in _hidden)
                        FaceFail(r, $"face.iris_inside: {name} does not show at rest: the layers over it leave no eye opening");
                }
                else r.notes.Add(_irises ? "face.iris_inside skipped: no gaze bone moves the iris" : "face.iris_inside and face.closed_hides_iris skipped: no iris layer");
                if (_closed >= 0)
                {
                    r.closedIris = _closed;
                    if (_closed > 0)
                        FaceFail(r, $"face.closed_hides_iris: {_closed} cells of the iris show through the closed lids at {_closedWorst} (limit 0)");
                }
                if (_featureIn <= 1f)
                {
                    r.featureInside = _featureIn; r.featureWorst = _featureWorst;
                    if (_featureIn < MinFeatureInside)
                        FaceFail(r, $"face.feature_inside: {_featureWorst} keeps {_featureIn:P2} of its pixels on the head (limit {MinFeatureInside:P1}): the head turn carries it off the face");
                }
                else r.notes.Add("face.feature_inside skipped: no head layer or no face layer");
            }
        }

        // face.step: two seconds at 60 steps a second with every parameter thrown from one end
        // to the other and a blink, run through RigDriver2D.Tick as a frame is (pose, face,
        // springs, motion None). The largest move of any skinned vertex between two steps, in
        // document pixels: what the smoothing lets through.
        static float FaceStep(RigDriver2D drv, FaceDriver2D face, SpriteSkin[] skins, float ppu)
        {
            RigDriver2D.Motion motion = drv.motion;
            drv.motion = RigDriver2D.Motion.None;
            drv.ResetPose();
            face.blink = face.idleMotion = face.saccades = face.usePointer = false;
            face.lookTarget = null;
            face.voiceLevel = 0f;
            face.angleX = face.angleY = face.angleZ = face.bodyAngleX = face.eyeBallX = face.eyeBallY = face.mouthOpenY = 0f;
            face.eyeOpen = 1f;
            face.Restart();
            float worst = 0f;
            Vector2[][] before = null;
            Sprite[] shown = null;
            for (int i = 0; i < 120; i++)
            {
                int q = i / 30;
                face.angleX = q == 0 ? 30f : q == 1 ? -30f : 0f;
                face.eyeBallX = q == 0 ? 1f : q == 1 ? -1f : 0f;
                face.angleY = q == 1 ? 30f : q == 2 ? -30f : 0f;
                face.eyeBallY = q == 2 ? 1f : 0f;
                face.angleZ = q == 2 ? 30f : 0f;
                face.bodyAngleX = q == 1 ? 10f : q == 2 ? -10f : 0f;
                face.mouthOpenY = q == 2 ? 1f : 0f;
                if (i == 90) face.Blink();
                drv.Tick(1f / 60f);
                Vector2[][] now = skins.Select(PoseRaster2D.Skin).ToArray();
                Sprite[] sprites = skins.Select(k => k.GetComponent<SpriteRenderer>().sprite).ToArray();
                if (before != null)
                    for (int k = 0; k < now.Length; k++)
                        if (sprites[k] == shown[k] && now[k].Length == before[k].Length)       // a swapped state is another mesh
                            for (int v = 0; v < now[k].Length; v++) worst = Mathf.Max(worst, (now[k][v] - before[k][v]).magnitude * ppu);
                before = now; shown = sprites;
            }
            face.angleX = face.angleY = face.angleZ = face.bodyAngleX = face.eyeBallX = face.eyeBallY = face.mouthOpenY = 0f;
            face.Pose(FaceDriver2D.Values.Rest);
            drv.motion = motion;
            drv.ResetPose();
            return worst;
        }

        /// <summary>The pose gate alone on an imported, rigged PSB (its variant when there is one),
        /// with extra poses after the standard ones.</summary>
        public static Result PoseCheck(string psb, params (string name, Action<RigDriver2D> set)[] extra)
        {
            var r = new Result { psb = psb };
            var dp = Provider(psb);
            var layers = ReadLayers(dp, dp.GetSpriteRects(), dp.GetDataProvider<ICharacterDataProvider>().GetCharacterData());
            string variant = Path.ChangeExtension(psb, null) + "_Rig.prefab";
            PoseGate(AssetDatabase.LoadAssetAtPath<GameObject>(variant) != null ? variant : psb, psb, layers, r, extra);
            return r;
        }

        // ------------------------------------------------------------------ gates

        /// <summary>What the import produced: rigged sprites, weight sums, and the state of every
        /// SpriteSkin on an instance of the generated prefab.</summary>
        public static void Verify(string path, Result r)
        {
            var sprites = AssetDatabase.LoadAllAssetsAtPath(path).OfType<Sprite>().ToArray();
            r.sprites = sprites.Length;
            foreach (Sprite s in sprites)
            {
                if (s.GetBones().Length > 0) r.rigged++;
                else r.problems.Add("layer without bones: " + s.name);
                var w = s.GetVertexAttribute<BoneWeight>(VertexAttribute.BlendWeight);
                int bad = 0;
                foreach (BoneWeight bw in w) if (Mathf.Abs(bw.weight0 + bw.weight1 + bw.weight2 + bw.weight3 - 1f) > 1e-3f) bad++;
                if (w.Length == 0 && s.GetBones().Length > 0) bad = s.GetVertexCount();
                if (bad > 0) r.problems.Add($"{s.name}: {bad} vertices whose weights do not sum to 1");
                r.badWeights += bad;
            }
            var model = AssetDatabase.LoadAssetAtPath<GameObject>(path);
            if (model == null) { r.problems.Add("no generated prefab"); return; }
            var inst = (GameObject)PrefabUtility.InstantiatePrefab(model);
            try
            {
                foreach (SpriteSkin sk in inst.GetComponentsInChildren<SpriteSkin>(true))
                {
                    r.skins++;
                    SpriteSkinState st = SkinState(sk);
                    if (st == SpriteSkinState.Ready) r.skinsReady++;
                    else r.problems.Add($"SpriteSkin {sk.name}: {st}");
                }
            }
            finally { UnityEngine.Object.DestroyImmediate(inst); }
            if (r.skins == 0) r.problems.Add("the generated prefab has no SpriteSkin");
        }

        /// <summary>The package's validity ladder (internal there) from public data.</summary>
        public static SpriteSkinState SkinState(SpriteSkin sk)
        {
            var sr = sk.GetComponent<SpriteRenderer>();
            Sprite s = sr ? sr.sprite : null;
            if (s == null) return SpriteSkinState.SpriteNotFound;
            int bind = s.GetBindPoses().Length;
            if (bind == 0) return SpriteSkinState.SpriteHasNoSkinningInformation;
            if (sk.rootBone == null) return SpriteSkinState.RootTransformNotFound;
            Transform[] t = sk.boneTransforms;
            if (t == null) return SpriteSkinState.InvalidTransformArray;
            if (t.Length != bind) return SpriteSkinState.InvalidTransformArrayLength;
            if (t.Any(x => x == null)) return SpriteSkinState.TransformArrayContainsNull;
            return SpriteSkinState.Ready;
        }

        // ------------------------------------------------------------------ face states

        static string DefaultLabel(string category, IEnumerable<string> labels)
        {
            var l = labels.ToList();
            string c = Rig2DLayout.Lower(category);
            string want = c.StartsWith("mouth") ? "closed" : c.StartsWith("eye") ? "open" : null;
            return l.FirstOrDefault(x => Rig2DLayout.Lower(x) == want) ?? l[0];
        }

        static string BuildLibrary(string psb, IEnumerable<string> layerNames, Result r)
        {
            var groups = Rig2DLayout.SwapGroups(layerNames);
            if (groups.Count == 0) { r.notes.Add("no swappable states (eyes_open / eyes_closed …): no library"); return null; }
            var sprites = AssetDatabase.LoadAllAssetsAtPath(psb).OfType<Sprite>().ToDictionary(s => s.name);
            var entries = new List<SpriteLibraryBuilder.Entry>();
            foreach (var g in groups)
                foreach (var (label, layer) in g.Value)
                    if (sprites.TryGetValue(layer, out Sprite s))
                        entries.Add(new SpriteLibraryBuilder.Entry { category = g.Key, label = label, sprite = s, source = psb });
            if (entries.Count == 0) return null;
            return SpriteLibraryBuilder.Build(entries, Path.ChangeExtension(psb, null) + "_Faces", null);
        }

        // Copies the rig's face block into the component. True when anything changed.
        static bool FillFace(FaceDriver2D fd, Rig2DLayout.FaceRig face)
        {
            var parallax = face.parallax.Select(p => new FaceDriver2D.Parallax { bone = p.bone, k = p.k }).ToArray();
            var gaze = face.gaze.Select(g => new FaceDriver2D.Gaze { bone = g.bone, rx = g.rx, ry = g.ry }).ToArray();
            var lids = face.lids.Select(l => new FaceDriver2D.Lid { bone = l.bone, dx = l.dx, dy = l.dy }).ToArray();
            bool same = Mathf.Approximately(fd.headWidth, face.headW) && Mathf.Approximately(fd.maxShift, face.maxShift)
                && fd.parallax != null && fd.parallax.Length == parallax.Length && fd.gaze != null && fd.gaze.Length == gaze.Length
                && !parallax.Where((p, i) => p.bone != fd.parallax[i].bone || !Mathf.Approximately(p.k, fd.parallax[i].k)).Any()
                && !gaze.Where((g, i) => g.bone != fd.gaze[i].bone || !Mathf.Approximately(g.rx, fd.gaze[i].rx) || !Mathf.Approximately(g.ry, fd.gaze[i].ry)).Any()
                && fd.lids != null && fd.lids.Length == lids.Length
                && !lids.Where((l, i) => l.bone != fd.lids[i].bone || !Mathf.Approximately(l.dx, fd.lids[i].dx) || !Mathf.Approximately(l.dy, fd.lids[i].dy)).Any();
            if (same) return false;
            fd.headWidth = face.headW; fd.maxShift = face.maxShift; fd.parallax = parallax; fd.gaze = gaze; fd.lids = lids;
            return true;
        }

        // An existing variant keeps a person's edits. Two things are still brought up to date: a
        // variant from before FaceDriver2D gets the component, and the values that come from the
        // rig (head width, shift, parallax and gaze bones) follow the rig.
        static void UpgradeVariant(string path, Rig2DLayout.FaceRig face, Result r)
        {
            GameObject root = PrefabUtility.LoadPrefabContents(path);
            try
            {
                if (root.GetComponent<RigDriver2D>() == null) { r.notes.Add("variant kept as it is (no RigDriver2D on it): " + path); return; }
                var changes = new List<string>();
                var fd = root.GetComponent<FaceDriver2D>();
                if (fd == null)
                {
                    fd = root.AddComponent<FaceDriver2D>();
                    changes.Add("FaceDriver2D added (blink, blinkInterval and mouthOpen as they were set on RigDriver2D are not carried over: set them on FaceDriver2D)");
                }
                if (FillFace(fd, face)) changes.Add("its face block follows the rig (" + face.source + ")");
                if (changes.Count == 0) { r.notes.Add("variant kept as it is: " + path); return; }
                PrefabUtility.SaveAsPrefabAsset(root, path);
                r.notes.Add("variant kept: " + path + "; " + string.Join("; ", changes));
            }
            finally { PrefabUtility.UnloadPrefabContents(root); }
        }

        static string BuildVariant(string psb, string library, RigDriver2D.View view, bool facesRight, List<Bone2D> bones, Rig2DLayout.FaceRig face, Result r, List<Rig2DLayout.SwayRig> sway = null)
        {
            string path = Path.ChangeExtension(psb, null) + "_Rig.prefab";
            if (AssetDatabase.LoadAssetAtPath<GameObject>(path) != null) { UpgradeVariant(path, face, r); return path; }
            var model = AssetDatabase.LoadAssetAtPath<GameObject>(psb);
            var inst = (GameObject)PrefabUtility.InstantiatePrefab(model);
            try
            {
                var all = inst.GetComponentsInChildren<Transform>(true);
                var drv = inst.AddComponent<RigDriver2D>();
                drv.view = view;
                drv.facesRight = facesRight;
                var eyes = new List<SpriteResolver>();
                var mouths = new List<SpriteResolver>();
                if (library != null)
                {
                    var asset = AssetDatabase.LoadAssetAtPath<SpriteLibraryAsset>(library);
                    inst.AddComponent<SpriteLibrary>().spriteLibraryAsset = asset;
                    foreach (var g in Rig2DLayout.SwapGroups(all.Where(t => t.GetComponent<SpriteRenderer>()).Select(t => t.name)))
                    {
                        string def = DefaultLabel(g.Key, g.Value.Select(x => x.label));
                        foreach (var (label, layer) in g.Value)
                        {
                            Transform t = all.FirstOrDefault(x => x.name == layer && x.GetComponent<SpriteRenderer>());
                            if (t == null) continue;
                            if (label != def) { t.gameObject.SetActive(false); continue; }
                            t.gameObject.SetActive(true);
                            var sr = t.GetComponent<SpriteRenderer>();
                            if (sr) sr.enabled = true;
                            var skin = t.GetComponent<SpriteSkin>();
                            if (skin) skin.autoRebind = true;
                            var res = t.gameObject.AddComponent<SpriteResolver>();
                            res.SetCategoryAndLabel(g.Key, label);
                            string c = Rig2DLayout.Lower(g.Key);
                            if (c.StartsWith("eye")) eyes.Add(res);
                            else if (c.StartsWith("mouth")) mouths.Add(res);
                        }
                    }
                }
                drv.eyes = eyes.ToArray();
                drv.mouths = mouths.ToArray();
                // a spring bone by its name (hair, bag, tail …) or by the rig file's sway rows, which
                // also carry the idle's small turns and a spring's own gravity
                sway = sway ?? new List<Rig2DLayout.SwayRig>();
                drv.springBones = all.Where(t => t.GetComponent<SpriteRenderer>() == null && t != inst.transform
                    && (Rig2DLayout.IsSpring(t.name) || sway.Any(w => w.spring && w.bone == t.name))).ToArray();
                drv.springGravities = drv.springBones.Select(t => sway.Where(w => w.bone == t.name).Select(w => w.gravity).DefaultIfEmpty(-1f).First()).ToArray();
                drv.sways = sway.Where(w => w.deg != 0f).Select(w => new RigDriver2D.Sway { bone = w.bone, deg = w.deg, period = w.period, phase = w.phase }).ToArray();
                // each spring swings at its own bone's length (pixels to the root's units)
                Sprite any = AssetDatabase.LoadAllAssetsAtPath(psb).OfType<Sprite>().FirstOrDefault();
                float ppu = any != null ? any.pixelsPerUnit : 100f;
                drv.springLengths = drv.springBones.Select(t =>
                {
                    Bone2D b = bones.FirstOrDefault(x => x.name == t.name);
                    return b == null ? 0f : (b.tail - b.head).magnitude / ppu;
                }).ToArray();
                FillFace(inst.AddComponent<FaceDriver2D>(), face);
                PrefabUtility.SaveAsPrefabAsset(inst, path);
            }
            finally { UnityEngine.Object.DestroyImmediate(inst); }
            return path;
        }
    }
}
