// AutoRig2DTests — EditMode tests for AutoRig2D, RigDriver2D and FaceDriver2D. A small layered character is
// written as a PSB in the test (raw channels, luni and lyid per layer), imported by the PSD
// Importer and rigged from its layer names alone. Then: every layer has bones and every weight
// sums to 1; every SpriteSkin of the generated prefab and of the variant is Ready; the face
// library swaps the eyes; a raised arm, skinned on the CPU from the imported data and masked by
// the layer's own alpha, opens no hole and keeps the shoulder covered; the side run moves the
// legs in opposite phase; the spring on the bag stays finite and inside its angle limit; the pose
// gate passes the rig and fails a torso mesh with triangles missing; the rig.json reader flips y and
// normalises weights; a rig-file layer the PSB lacks is a problem; and on a board the push and the
// ollie keep the feet planted, the push foot on the ground and the board down while riding.
//
// The face (FaceDriver2D), on the same courier and on one with an iris and an eye white per side
// under lids with an opening, half states and back hair: the smoothing reaches its target and
// never passes it; a blink closes fast and opens more slowly, through the half lids when the
// library has them and on two states when it does not; the label swaps; offsets do not add up
// from frame to frame under motion None; a rig file with no face block still rigs and blinks, and
// a variant from before FaceDriver2D gets the component; the face gates pass the rig, catch an
// iris pushed outside the eye opening and closed lids that leave it showing; a rig file's face
// block is read and follows the bone renames; a part on four bones keeps its two weights per
// vertex on the bones it named; the ordered composite's union is the unordered raster; and a
// normal map of the document is repacked texel for texel to the importer's atlas.
//
// Drop into an Editor test assembly (UNITY_INCLUDE_TESTS) that references the assemblies holding
// AutoRig2D.cs, Rig2DLayout.cs, PoseRaster2D.cs, SpriteLibraryBuilder.cs, RigDriver2D.cs and
// FaceDriver2D.cs, plus
// Unity.2D.Animation.Runtime/.Editor and Unity.2D.Psdimporter.Editor. Needs graphics (not
// -nographics): the layer alpha comes from a readable copy of the imported texture.
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text;
using NUnit.Framework;
using UnityEditor;
using UnityEditor.U2D.Sprites;
using UnityEngine;
using UnityEngine.Rendering;
using UnityEngine.U2D;
using UnityEngine.U2D.Animation;

namespace UnityDev.Rig2D.Tests
{
    public class AutoRig2DTests
    {
        const string Folder = "Assets/AutoRig2DTests_Temp";
        const string Psb = Folder + "/Courier2D.psb";
        const string FacePsb = Folder + "/Courier2D_face.psb";
        const int W = 200, H = 320;
        AutoRig2D.Result _result, _faceResult;
        readonly List<GameObject> _made = new List<GameObject>();
        readonly List<Object> _madeObjects = new List<Object>();

        [OneTimeSetUp]
        public void Build()
        {
            if (AssetDatabase.IsValidFolder(Folder)) AssetDatabase.DeleteAsset(Folder);
            _faceResult = null;
            AssetDatabase.CreateFolder("Assets", "AutoRig2DTests_Temp");
            File.WriteAllBytes(Psb, SyntheticPsb.Courier(W, H));
            AssetDatabase.ImportAsset(Psb, ImportAssetOptions.ForceSynchronousImport);
            _result = AutoRig2D.Rig(Psb, new AutoRig2D.Options());
        }

        [OneTimeTearDown]
        public void Remove() => AssetDatabase.DeleteAsset(Folder);

        [TearDown]
        public void TearDown()
        {
            foreach (GameObject go in _made) if (go) Object.DestroyImmediate(go);
            foreach (Object o in _madeObjects) if (o) Object.DestroyImmediate(o);
            _made.Clear(); _madeObjects.Clear();
        }

        GameObject Spawn(string path)
        {
            var go = (GameObject)PrefabUtility.InstantiatePrefab(AssetDatabase.LoadAssetAtPath<GameObject>(path));
            _made.Add(go);
            return go;
        }

        // a bone: the Transform of that name that renders nothing
        static Transform Bone(GameObject root, string name)
        {
            Transform[] all = root.GetComponentsInChildren<Transform>(true);
            Transform t = all.FirstOrDefault(x => x.name == name && x.GetComponent<SpriteRenderer>() == null);
            Assert.IsNotNull(t, "no bone " + name + " among " + string.Join(", ", all.Select(x => x.name)));
            return t;
        }

        [Test]
        public void EveryLayerIsRiggedAndWeightsSumToOne()
        {
            Assert.IsTrue(_result.Ok, _result.ToJson());
            Sprite[] sprites = AssetDatabase.LoadAllAssetsAtPath(Psb).OfType<Sprite>().ToArray();
            Assert.AreEqual(SyntheticPsb.LayerCount, sprites.Length);
            foreach (Sprite s in sprites)
            {
                Assert.Greater(s.GetBones().Length, 0, s.name + " has no bones");
                var w = s.GetVertexAttribute<BoneWeight>(VertexAttribute.BlendWeight);
                Assert.AreEqual(s.GetVertexCount(), w.Length, s.name);
                foreach (BoneWeight b in w)
                    Assert.AreEqual(1f, b.weight0 + b.weight1 + b.weight2 + b.weight3, 1e-3f, s.name);
            }
            Assert.IsFalse(AutoRig2D.IsHandRigged(Psb), "our own bones read as a hand rig");
        }

        [Test]
        public void SkeletonFollowsTheNamingConvention()
        {
            var dp = new SpriteDataProviderFactories();
            dp.Init();
            var p = dp.GetSpriteEditorDataProviderFromObject(AssetImporter.GetAtPath(Psb));
            p.InitSpriteEditorDataProvider();
            var cd = p.GetDataProvider<UnityEditor.U2D.Animation.ICharacterDataProvider>().GetCharacterData();
            var names = cd.bones.Select(b => b.name).ToList();
            foreach (string n in new[] { "hips", "chest", "neck", "face", "shoulder_L", "elbow_L", "wrist_L", "shoulder_R", "hip_L", "knee_L", "ankle_L", "bag_pivot", "hair_front_pivot" })
                Assert.Contains(n, names);
            SpriteBone Bone(string n) => cd.bones[names.IndexOf(n)];
            Assert.AreEqual("shoulder_L", names[Bone("elbow_L").parentId]);
            Assert.AreEqual("chest", names[Bone("shoulder_L").parentId]);
            Assert.AreEqual("hips", names[Bone("hip_R").parentId]);
            Assert.AreEqual("neck", names[Bone("hair_front_pivot").parentId]);
            Assert.AreNotEqual("neck", names[Bone("bag_pivot").parentId]);
            Assert.IsFalse(names.Any(n => n.EndsWith("_1")), "a bone shares a layer's name");
        }

        [Test]
        public void EverySpriteSkinIsReady()
        {
            foreach (string path in new[] { Psb, _result.variant })
            {
                Assert.IsNotNull(path);
                SpriteSkin[] skins = Spawn(path).GetComponentsInChildren<SpriteSkin>(true);
                Assert.AreEqual(SyntheticPsb.LayerCount, skins.Length, path);
                foreach (SpriteSkin sk in skins)
                    Assert.AreEqual(SpriteSkinState.Ready, AutoRig2D.SkinState(sk), path + " " + sk.name);
            }
        }

        [Test]
        public void VariantSwapsEyesAndMouthThroughTheLibrary()
        {
            Assert.IsNotNull(_result.library);
            GameObject go = Spawn(_result.variant);
            var drv = go.GetComponent<RigDriver2D>();
            Assert.IsNotNull(drv);
            Assert.AreEqual(1, drv.eyes.Length);
            Assert.AreEqual(1, drv.mouths.Length);
            Assert.IsFalse(go.GetComponentsInChildren<Transform>(true).First(t => t.name == "eyes_closed").gameObject.activeSelf);
            drv.Bind();
            SpriteRenderer eyes = drv.eyes[0].GetComponent<SpriteRenderer>();
            Assert.AreEqual("eyes_open", eyes.sprite.name);
            drv.SetEyes(false);
            Assert.AreEqual("eyes_closed", eyes.sprite.name);
            drv.SetMouth(true);
            Assert.AreEqual("mouth_open", drv.mouths[0].GetComponent<SpriteRenderer>().sprite.name);
            Assert.IsTrue(drv.springBones.Any(t => t.name == "bag_pivot"), "the bag layer should give a spring bone");
        }

        [Test]
        public void RaisedArmOpensNoHoleAndKeepsTheShoulderCovered()
        {
            GameObject go = Spawn(Psb);
            var drv = go.AddComponent<RigDriver2D>();
            drv.Bind();
            float ppu = ((UnityEditor.U2D.PSD.PSDImporter)AssetImporter.GetAtPath(Psb)).spritePixelsPerUnit;
            var tex = Readable();
            Transform hand = Bone(go, "wrist_L");
            Vector3 handRest = hand.position;
            Raster rest = Raster.Of(go, tex, ppu);
            drv.PoseArmUp();
            Transform shoulder = Bone(go, "shoulder_L");
            Assert.Greater(Vector3.Distance(hand.position, handRest) * ppu, 40f, "the arm did not move: the test would pass on nothing");
            Raster posed = Raster.Of(go, tex, ppu);
            // a hole the pose opened: background the outside cannot reach, where the rest pose was painted
            bool[] enclosed = posed.Enclosed();
            int newHoles = 0;
            for (int i = 0; i < enclosed.Length; i++) if (enclosed[i] && rest.on[i]) newHoles++;
            Assert.LessOrEqual(newHoles, 4, "raising the arm opened enclosed holes (px)");
            float cover = posed.DiskCoverage(shoulder.position, 6f / ppu);
            Assert.GreaterOrEqual(cover, 0.97f, "the shoulder joint is not covered once the arm is raised");
        }

        [Test]
        public void PoseGatePassesTheRigAndCatchesACutMesh()
        {
            Assert.Greater(_result.poseHoles.Count, 1, "the pose gate did not run: " + _result.ToJson());
            Assert.AreEqual(0, _result.poseHoles[0].holes, "solid pixels at rest that no triangle draws");
            Assert.IsFalse(_result.problems.Any(p => p.StartsWith("pose gate")), _result.ToJson());
            // a torso mesh with every third triangle gone, as a hand edit or a careless mesher
            // leaves it: background shows through the body at rest
            const string psb = Folder + "/Courier2D_cut.psb";
            File.WriteAllBytes(psb, SyntheticPsb.Courier(W, H));
            AssetDatabase.ImportAsset(psb, ImportAssetOptions.ForceSynchronousImport);
            Assert.IsTrue(AutoRig2D.Rig(psb, new AutoRig2D.Options { variant = false }).Ok);
            var f = new SpriteDataProviderFactories();
            f.Init();
            var dp = f.GetSpriteEditorDataProviderFromObject(AssetImporter.GetAtPath(psb));
            dp.InitSpriteEditorDataProvider();
            var mesh = dp.GetDataProvider<ISpriteMeshDataProvider>();
            SpriteRect torso = dp.GetSpriteRects().First(x => x.name == "torso");
            int[] idx = mesh.GetIndices(torso.spriteID);
            mesh.SetIndices(torso.spriteID, Enumerable.Range(0, idx.Length / 3).Where(t => t % 3 != 0).SelectMany(t => new[] { idx[3 * t], idx[3 * t + 1], idx[3 * t + 2] }).ToArray());
            mesh.SetEdges(torso.spriteID, Rig2DLayout.BoundaryEdges(mesh.GetIndices(torso.spriteID)));
            dp.Apply();
            ((UnityEditor.U2D.PSD.PSDImporter)AssetImporter.GetAtPath(psb)).SaveAndReimport();
            AutoRig2D.Result cut = AutoRig2D.PoseCheck(psb);
            Assert.Greater(cut.poseHoles[0].holes, 0, cut.ToJson());
            Assert.IsTrue(cut.problems.Any(p => p.Contains("drawn by no triangle")), "a cut mesh passed the pose gate: " + cut.ToJson());
        }

        [Test]
        public void SideRunMovesTheLegsInOppositePhase()
        {
            GameObject go = Spawn(_result.variant);
            var drv = go.GetComponent<RigDriver2D>();
            drv.view = RigDriver2D.View.Side;
            drv.motion = RigDriver2D.Motion.Run;
            drv.Bind();
            Transform l = Bone(go, "hip_L");
            Transform r = Bone(go, "hip_R");
            Quaternion l0 = l.localRotation, r0 = r.localRotation;
            drv.Evaluate(drv.stride * 0.25f);
            float dl = Mathf.DeltaAngle(0, (Quaternion.Inverse(l0) * l.localRotation).eulerAngles.z);
            float dr = Mathf.DeltaAngle(0, (Quaternion.Inverse(r0) * r.localRotation).eulerAngles.z);
            Assert.Greater(Mathf.Abs(dl), 20f);
            Assert.Less(dl * dr, 0f, "the legs swing together");
            drv.ResetPose();
            Assert.AreEqual(0f, Quaternion.Angle(l0, l.localRotation), 1e-3f);
        }

        [Test]
        public void HeldPropRidesItsWristAndTheAttackPokesForward()
        {
            var bones = new Dictionary<string, Bone2D>
            {
                ["hips"] = new Bone2D("hips", "", new Vector2(0, 0), new Vector2(0, 10)),
                ["wrist_near"] = new Bone2D("wrist_near", "elbow_near", new Vector2(60, 40), new Vector2(70, 40)),
                ["wrist_far"] = new Bone2D("wrist_far", "elbow_far", new Vector2(-60, 40), new Vector2(-70, 40)),
            };
            // a pole whose centroid sits by the hips: the layer's side, not distance, picks the bone
            var pole = new Layer2D { name = "prop_pole_near", rect = new RectInt(-2, -2, 4, 4), mask = Enumerable.Repeat(true, 16).ToArray() };
            CollectionAssert.AreEqual(new[] { "wrist_near" }, Rig2DLayout.PartBones(pole, bones));
            Assert.AreEqual(0f, RigDriver2D.AttackCurve(0f), 1e-4f);
            Assert.AreEqual(-1f, RigDriver2D.AttackCurve(0.4f), 1e-3f);
            Assert.AreEqual(1f, RigDriver2D.AttackCurve(0.58f), 1e-4f);
            Assert.AreEqual(0f, RigDriver2D.AttackCurve(0.999f), 1e-3f);

            GameObject go = Spawn(_result.variant);
            var drv = go.GetComponent<RigDriver2D>();
            drv.view = RigDriver2D.View.Side;
            drv.facesRight = true;
            drv.motion = RigDriver2D.Motion.Attack;
            drv.attackSide = "L";
            drv.Bind();
            Transform sh = Bone(go, "shoulder_L");
            Quaternion s0 = sh.localRotation;
            float Turn() => Mathf.DeltaAngle(0, (Quaternion.Inverse(s0) * sh.localRotation).eulerAngles.z);
            drv.Evaluate(0.4f * drv.attackPeriod);
            float back = Turn();
            drv.Evaluate(0.58f * drv.attackPeriod);
            float hit = Turn();
            Assert.Less(back, -10f, "the arm draws back first");
            Assert.Greater(hit, 15f, "then pokes forward, toward the facing");
            drv.facesRight = false;
            drv.Evaluate(0.58f * drv.attackPeriod);
            Assert.Less(Turn(), -15f, "art facing left pokes to the left");
        }

        // a side-view skater as bare bones (no art: the driver's fallbacks size the board and soles):
        // hips with two bent legs and a board under them
        GameObject Skater()
        {
            var root = new GameObject("Skater2D");
            _made.Add(root);
            Transform B(string n, Transform parent, Vector2 at)
            {
                var t = new GameObject(n).transform;
                t.SetParent(parent, false);
                t.position = at;
                return t;
            }
            Transform hips = B("hips", root.transform, new Vector2(0f, 0.95f));
            B("chest", hips, new Vector2(0f, 1.3f));
            foreach (var (s, x) in new[] { ("near", 0.12f), ("far", -0.12f) })
            {
                Transform hip = B("hip_" + s, hips, new Vector2(0.4f * x, 0.95f));
                Transform knee = B("knee_" + s, hip, new Vector2(x + 0.06f, 0.52f));
                Transform ankle = B("ankle_" + s, knee, new Vector2(x, 0.12f));
                B("toe_" + s, ankle, new Vector2(x + 0.08f, 0.1f));
            }
            B("board", hips, new Vector2(0f, 0.08f));
            return root;
        }

        [Test]
        public void BoardKeepsTheFeetPlantedThroughThePushAndTheOllie()
        {
            var board = new Layer2D { name = "prop_board", rect = new RectInt(-20, -4, 40, 8), mask = Enumerable.Repeat(true, 320).ToArray() };
            CollectionAssert.AreEqual(new[] { "board" }, Rig2DLayout.PartBones(board, new Dictionary<string, Bone2D>
            {
                ["hips"] = new Bone2D("hips", "", Vector2.zero, Vector2.up),
                ["board"] = new Bone2D("board", "hips", Vector2.zero, Vector2.right),
                ["ankle_near"] = new Bone2D("ankle_near", "knee_near", new Vector2(5, 0), new Vector2(8, 0)),
            }), "a prop with no side rides the board bone");
            GameObject go = Skater();
            var drv = go.AddComponent<RigDriver2D>();
            drv.view = RigDriver2D.View.Side;
            drv.facesRight = true;
            drv.Bind();
            Assert.IsTrue(drv.HasBoard);
            Assert.AreEqual("far", drv.PushKey, "the foot over the tail pushes");
            Transform b = Bone(go, "board"), near = Bone(go, "ankle_near"), far = Bone(go, "ankle_far");
            Vector3 b0 = b.position, n0 = near.position, f0 = far.position;
            float nearestX = float.MaxValue;
            foreach (float u in new[] { 0.05f, 0.2f, 0.32f, 0.4f, 0.5f, 0.57f, 0.7f, 0.9f })
            {
                drv.Push(u * drv.pushPeriod);
                Assert.Less(Vector3.Distance(b.position, b0), 1e-4f, "the board stays on the ground at " + u);
                Assert.Less(Vector3.Distance(near.position, n0), 0.01f, "the front foot stays on the deck at " + u);
                Assert.LessOrEqual(drv.FootMiss, AutoRig2D.MaxFootMiss, "u " + u);
                Assert.LessOrEqual(drv.SinkBelowGround, AutoRig2D.MaxSink, "u " + u);
                if (u >= 0.32f && u <= 0.58f) Assert.LessOrEqual(drv.PushGap, AutoRig2D.MaxPushGap, "the push foot is on the ground at " + u);
                else Assert.IsNaN(drv.PushGap);
                nearestX = Mathf.Min(nearestX, Mathf.Abs(far.position.x - n0.x));
            }
            Assert.Less(nearestX, 0.03f, "the pushing foot comes down beside the front foot (the legs cross)");
            drv.Push(0.95f * drv.pushPeriod);
            Assert.Less(Vector3.Distance(far.position, f0), 0.01f, "home on the tail");
            drv.Ollie(0.5f * drv.olliePeriod);
            Assert.Greater(drv.BoardLift, 0.1f, "the board is in the air at the top");
            Assert.LessOrEqual(drv.FootMiss, AutoRig2D.MaxFootMiss, "both feet stay on the board in the air");
            drv.Ollie(0.3f * drv.olliePeriod);
            Assert.Greater(Vector2.SignedAngle(Vector2.right, b.right), 5f, "the pop tips the nose up");
            Assert.LessOrEqual(drv.SinkBelowGround, AutoRig2D.MaxSink, "the tail does not dig into the ground");
            drv.ResetPose();
            Assert.Less(Vector3.Distance(b.position, b0), 1e-5f);
        }

        [Test]
        public void SpringStaysFiniteAndInsideItsLimit()
        {
            GameObject go = Spawn(_result.variant);
            var drv = go.GetComponent<RigDriver2D>();
            drv.motion = RigDriver2D.Motion.Idle;
            drv.Bind();
            Transform bag = Bone(go, "bag_pivot");
            Assert.Contains(bag, drv.springBones);
            for (int f = 0; f < 240; f++)
            {
                go.transform.position = new Vector3(Mathf.Sin(f * 0.2f) * 0.3f, 0, 0);   // shake the body
                drv.Evaluate(f / 60f);
                Quaternion animated = bag.rotation;
                drv.StepSprings(1f / 60f);
                Assert.IsFalse(float.IsNaN(bag.rotation.z), "NaN at frame " + f);
                Assert.LessOrEqual(Quaternion.Angle(animated, bag.rotation), drv.springMaxAngle + 0.5f, "frame " + f);
            }
            float settled = 0f;
            for (int f = 0; f < 240; f++)
            {
                drv.Evaluate(4f);
                Quaternion animated = bag.rotation;
                drv.StepSprings(1f / 60f);
                settled = Quaternion.Angle(animated, bag.rotation);
            }
            Assert.Less(settled, 20f, "the bag does not settle once the body stops");
        }

        [Test]
        public void RigFileBonesNamedLikeLayersAreRenamed()
        {
            // a rig file beside the PSB whose bones carry part names (head, hand_L, foot_R …): the
            // importer would rename those to head_1 and nothing would find them
            const string psb = Folder + "/Courier2D_file.psb";
            WriteWithRigFile(psb, "");
            AutoRig2D.Result r = AutoRig2D.Rig(psb, new AutoRig2D.Options { variant = false });
            Assert.IsTrue(r.Ok, r.ToJson());
            Assert.AreEqual("rig.json", r.source);
            GameObject go = Spawn(psb);
            foreach (string n in new[] { "neck", "wrist_L", "ankle_R", "shoulder_L", "knee_R" }) Bone(go, n);
            Assert.IsFalse(go.GetComponentsInChildren<Transform>(true).Any(t => t.name.EndsWith("_1")), "a bone was renamed by the importer");
            foreach (SpriteSkin sk in go.GetComponentsInChildren<SpriteSkin>(true))
                Assert.AreEqual(SpriteSkinState.Ready, AutoRig2D.SkinState(sk), sk.name);
        }

        [Test]
        public void RigFileLayerWithNoSpriteIsAProblem()
        {
            // the rig file meshes a layer the PSB does not have (renamed, or a stale import): the
            // rig would come back without it and every other gate would still pass
            const string psb = Folder + "/Courier2D_renamed.psb";
            WriteWithRigFile(psb, ",\"parts\":[{\"name\":\"scarf\",\"bones\":[\"chest\"],\"verts\":[90,80,110,80,100,100]," +
                                  "\"indices\":[0,1,2],\"bw\":[0,1,0,0,0,1,0,0,0,1,0,0]}]");
            AutoRig2D.Result r = AutoRig2D.Rig(psb, new AutoRig2D.Options { variant = false });
            Assert.IsFalse(r.Ok, "a rig-file layer with no sprite passed: " + r.ToJson());
            Assert.IsTrue(r.problems.Any(p => p.Contains("layer scarf of the rig file has no sprite")), r.ToJson());
            Assert.AreEqual(1, r.problems.Count, "only the missing layer is a problem: " + r.ToJson());
        }

        // the synthetic courier, and beside it a rig2d/1 file with its bones (named like parts) plus extra
        // (keys after "bones") and extra bone rows
        static void WriteWithRigFile(string psb, string extra, params string[] moreBones)
        {
            File.WriteAllBytes(psb, SyntheticPsb.Courier(W, H));
            var sb = new StringBuilder("{\"schema\":\"rig2d/1\",\"width\":" + W + ",\"height\":" + H + ",\"y_down\":true,\"view\":\"front\",\"bones\":[");
            var rows = new List<string>();
            void B(string n, string parent, float hx, float hy, float tx, float ty) =>
                rows.Add($"{{\"name\":\"{n}\",\"parent\":\"{parent}\",\"hx\":{hx},\"hy\":{H - hy},\"tx\":{tx},\"ty\":{H - ty}}}");
            B("hips", "", 100, 145, 100, 186); B("chest", "hips", 100, 186, 100, 243); B("head", "chest", 100, 243, 100, 304);
            foreach (var (k, m) in new[] { ("L", 1f), ("R", -1f) })
            {
                float X(float x) => 100 + m * (x - 100);
                B("upperarm_" + k, "chest", X(130), 226, X(138), 190); B("forearm_" + k, "upperarm_" + k, X(138), 190, X(144), 160);
                B("hand_" + k, "forearm_" + k, X(144), 160, X(148), 134);
                B("thigh_" + k, "hips", X(114), 132, X(116), 86); B("shin_" + k, "thigh_" + k, X(116), 86, X(118), 40);
                B("foot_" + k, "shin_" + k, X(118), 40, X(130), 18);
            }
            rows.AddRange(moreBones);
            sb.Append(string.Join(",", rows)).Append(']').Append(extra).Append('}');
            File.WriteAllText(Path.ChangeExtension(psb, ".rig2d.json"), sb.ToString());
            AssetDatabase.ImportAsset(psb, ImportAssetOptions.ForceSynchronousImport);
        }

        [Test]
        public void RigJsonIsReadInImagePixelsWithYDown()
        {
            const string json = "{\"canvas\":[100,200],\"bones\":[{\"name\":\"hips\",\"parent\":null,\"head\":[50,120],\"tail\":[50,80]}," +
                                "{\"name\":\"chest\",\"parent\":\"hips\",\"head\":[50,80],\"tail\":[50,20]}]," +
                                "\"parts\":{\"torso\":{\"bones\":[\"hips\",\"chest\"],\"vertices\":[[40,100],[60,100],[50,30]],\"indices\":[0,1,2]," +
                                "\"weights\":[[[0,2.0],[1,2.0]],[[0,1.0]],[[1,0.5],[0,0.0]]]}}}";
            var problems = new List<string>();
            Assert.IsTrue(Rig2DLayout.ReadRigJson(json, out Rig2DLayout.RigFile rig, problems), string.Join("; ", problems));
            Assert.AreEqual(new Vector2(50, 80), rig.bones[0].head);
            Assert.AreEqual(new Vector2(50, 180), rig.bones[1].tail);
            BoneWeight[] w = rig.parts["torso"].weights;
            Assert.AreEqual(0.5f, w[0].weight0, 1e-5f);
            Assert.AreEqual(1f, w[1].weight0 + w[1].weight1, 1e-5f);
            Assert.AreEqual(1, w[2].boneIndex0);
            // rig2d/1, as layer_split.py writes it: flat vertex and weight lists, view and facing
            const string flat = "{\"schema\":\"rig2d/1\",\"width\":100,\"height\":200,\"y_down\":true,\"view\":\"side\",\"facing\":\"left\"," +
                                "\"bones\":[{\"name\":\"hips\",\"parent\":\"\",\"hx\":50,\"hy\":120,\"tx\":50,\"ty\":80}]," +
                                "\"parts\":[{\"name\":\"pelvis\",\"bones\":[\"hips\"],\"verts\":[40,130,60,130,50,110],\"indices\":[0,1,2],\"bw\":[0,1,0,0,0,1,0,0,0,1,0,0]}," +
                                "{\"name\":\"empty\",\"bones\":[\"hips\"],\"verts\":[],\"indices\":[],\"bw\":[]}]}";
            Assert.IsTrue(Rig2DLayout.ReadRigJson(flat, out rig, problems), string.Join("; ", problems));
            Assert.AreEqual("side", rig.view);
            Assert.AreEqual("left", rig.facing);
            Assert.AreEqual(new Vector2(40, 70), rig.parts["pelvis"].vertices[0]);
            Assert.AreEqual(1f, rig.parts["pelvis"].weights[2].weight0, 1e-5f);
            Assert.IsFalse(rig.parts.ContainsKey("empty"), "an empty part is meshed by the tool, not read");
            Assert.IsFalse(Rig2DLayout.ReadRigJson("{\"canvas\":[1,1],\"bones\":[{\"name\":\"a\",\"parent\":\"x\",\"head\":[0,0],\"tail\":[0,1]}]}",
                                                   out _, problems = new List<string>()));
        }

        // ------------------------------------------------------------------ the face

        // the courier with a face to animate (iris and eye white per side, lids with an opening,
        // half states, back hair), rigged from its layers; built once, on first use
        AutoRig2D.Result FaceRig()
        {
            if (_faceResult != null) return _faceResult;
            File.WriteAllBytes(FacePsb, SyntheticPsb.Courier(W, H, true));
            AssetDatabase.ImportAsset(FacePsb, ImportAssetOptions.ForceSynchronousImport);
            return _faceResult = AutoRig2D.Rig(FacePsb, new AutoRig2D.Options());
        }

        // a variant's two drivers, bound, with every automatic source of the face off
        (RigDriver2D drv, FaceDriver2D face) Quiet(GameObject go)
        {
            var drv = go.GetComponent<RigDriver2D>();
            var face = go.GetComponent<FaceDriver2D>();
            Assert.IsNotNull(face, "the variant has no FaceDriver2D");
            face.blink = face.idleMotion = face.saccades = false;
            face.voiceLevel = 0f;
            drv.Bind();
            face.Bind();
            return (drv, face);
        }

        static List<string> Runs(IEnumerable<string> seq)
        {
            var runs = new List<string>();
            foreach (string s in seq) if (runs.Count == 0 || runs[runs.Count - 1] != s) runs.Add(s);
            return runs;
        }

        [Test]
        public void SmoothingConvergesWithoutOvershoot()
        {
            float x = 0f, v = 0f, last = 0f;
            for (int i = 0; i < 120; i++)
            {
                x = FaceDriver2D.Damp(x, 30f, ref v, 0.16f, 1f / 60f);
                Assert.GreaterOrEqual(x, last - 1e-5f, "step " + i + " goes back");
                Assert.LessOrEqual(x, 30f + 1e-4f, "step " + i + " passes the target");
                last = x;
            }
            Assert.AreEqual(30f, x, 0.05f, "not there after two seconds");
            // a long step is still short of the target, never past it
            v = 0f;
            Assert.LessOrEqual(FaceDriver2D.Damp(0f, 30f, ref v, 0.16f, 0.5f), 30f);

            var (_, face) = Quiet(Spawn(_result.variant));
            face.angleX = 30f; face.eyeBallX = -1f;
            float a = 0f, e = 0f;
            int headThere = -1, eyesThere = -1;
            for (int i = 0; i < 120; i++)
            {
                face.Step(1f / 60f);
                Assert.GreaterOrEqual(face.Current.angleX, a - 1e-4f);
                Assert.LessOrEqual(face.Current.angleX, 30f + 1e-3f);
                Assert.LessOrEqual(face.Current.eyeBallX, e + 1e-4f);
                Assert.GreaterOrEqual(face.Current.eyeBallX, -1f - 1e-4f);
                a = face.Current.angleX; e = face.Current.eyeBallX;
                if (headThere < 0 && a > 27f) headThere = i;
                if (eyesThere < 0 && e < -0.9f) eyesThere = i;
            }
            Assert.AreEqual(30f, a, 0.1f);
            Assert.AreEqual(-1f, e, 0.01f);
            Assert.Less(eyesThere, headThere, "the eyes arrive before the head");
        }

        [Test]
        public void LookAtLeadsWithTheEyesAndAGazeJumpBlinks()
        {
            GameObject go = Spawn(_result.variant);
            var (drv, face) = Quiet(go);
            face.blink = true; face.blinkInterval = 100f; face.doubleBlink = 0f;
            face.Restart();
            var target = new GameObject("LookTarget");
            _made.Add(target);
            target.transform.position = Bone(go, "face").position + Vector3.right * 100f;
            face.lookTarget = target.transform;
            face.Step(1f / 60f);
            Assert.IsTrue(face.Blinking, "a gaze jump across the eye blinks");
            for (int i = 0; i < 5; i++) face.Step(1f / 60f);
            Assert.Greater(face.Current.eyeBallX, 0.6f, "the eyes are on the target first");
            Assert.Less(face.Current.angleX, 0.5f * 30f * face.headFollow, "the head is still on its way");
            for (int i = 0; i < 300; i++) face.Step(1f / 60f);
            Assert.AreEqual(30f * face.headFollow, face.Current.angleX, 0.3f, "the head takes its share of the look");
            Assert.AreEqual(1f - face.headFollow, face.Current.eyeBallX, 0.02f, "the eyes give that share back");
            Assert.AreEqual(10f * face.bodyFollow, face.Current.bodyAngleX, 0.2f);
            Assert.IsFalse(face.Blinking);
            // a slow pursuit does not blink: the target crosses the eyes' range at half an eye a second
            float range = face.lookRange * face.headWidth / go.GetComponentInChildren<SpriteRenderer>().sprite.pixelsPerUnit;
            Assert.Greater(range, 0f);
            target.transform.position = Bone(go, "face").position + Vector3.right * 0.9f * range;
            for (int i = 0; i < 60; i++) face.Step(1f / 60f);
            float before = face.Current.eyeBallX + face.Current.angleX / 30f;
            for (int i = 0; i < 180; i++)
            {
                target.transform.position += Vector3.left * range * 0.5f / 60f;
                face.Step(1f / 60f);
                Assert.IsFalse(face.Blinking, "a slow pursuit blinked at step " + i);
            }
            Assert.Less(face.Current.eyeBallX + face.Current.angleX / 30f, before - 0.5f, "the look did not follow the target");
            // a spring bone swings at its own length; a stub falls back to 0.12 heights
            int bag = System.Array.FindIndex(drv.springBones, t => t.name == "bag_pivot");
            Assert.Greater(drv.springLengths[bag], 0.02f * drv.Height, "the bag's bone length was not filled in");
            Assert.AreEqual(drv.springLengths[bag], drv.SpringLength(bag), 1e-5f);
            drv.springLengths[bag] = 0.001f * drv.Height;
            Assert.AreEqual(0.12f * drv.Height, drv.SpringLength(bag), 1e-5f);
        }

        [Test]
        public void BlinkClosesFastOpensSlowerOnTwoStates()
        {
            var (drv, face) = Quiet(Spawn(_result.variant));
            Assert.IsFalse(face.EyesHaveHalf, "the plain courier has no half lids");
            face.blink = true; face.blinkInterval = 1f; face.doubleBlink = 0f; face.seed = 3;
            face.Restart();
            SpriteRenderer eyes = drv.eyes[0].GetComponent<SpriteRenderer>();
            var shown = new List<string>();
            int closing = 0, opening = 0, shut = 0;
            float before = 1f;
            for (int i = 0; i < 600; i++)
            {
                face.Step(1f / 60f);
                float lid = face.Current.eyeOpen;
                if (lid < before) closing++;
                if (lid > before) opening++;
                before = lid;
                shown.Add(eyes.sprite.name);
                if (eyes.sprite.name == "eyes_closed") shut++;
            }
            List<string> runs = Runs(shown);
            int blinks = runs.Count(s => s == "eyes_closed");
            Assert.GreaterOrEqual(blinks, 4, "ten seconds at a one-second interval: " + string.Join(" ", runs));
            Assert.AreEqual("eyes_open", runs[runs.Count - 1]);
            CollectionAssert.AreEquivalent(new[] { "eyes_open", "eyes_closed" }, runs.Distinct().ToList(), "two states only");
            Assert.Less(closing, opening, "the lids close faster than they open");
            float each = shut / 60f / blinks;
            Assert.That(each, Is.InRange(0.06f, 0.3f), "seconds shut per blink");
            // a double blink: the second follows within a fifth of a second
            face.blink = false; face.doubleBlink = 1f; face.blinkInterval = 30f; face.Restart();
            face.blink = true;
            face.Blink();
            shown.Clear();
            for (int i = 0; i < 60; i++) { face.Step(1f / 60f); shown.Add(eyes.sprite.name); }
            Assert.AreEqual(2, Runs(shown).Count(s => s == "eyes_closed"), "one blink asked, a second follows: " + string.Join(" ", Runs(shown)));
        }

        [Test]
        public void ThreeStatesAndLabelSwapsOnTheFaceRig()
        {
            AutoRig2D.Result r = FaceRig();
            Assert.IsTrue(r.Ok, r.ToJson());
            GameObject go = Spawn(r.variant);
            var (drv, face) = Quiet(go);
            Assert.IsTrue(face.EyesHaveHalf && face.MouthHasHalf, "the library has no half label");
            SpriteRenderer eyes = drv.eyes[0].GetComponent<SpriteRenderer>(), mouth = drv.mouths[0].GetComponent<SpriteRenderer>();
            foreach (string hidden in new[] { "eyes_half", "eyes_closed", "mouth_half", "mouth_open" })
                Assert.IsFalse(go.GetComponentsInChildren<Transform>(true).First(t => t.name == hidden).gameObject.activeSelf, hidden);
            // label overloads on the driver; the bool forms still work; an unknown label changes nothing
            drv.SetEyes("half"); Assert.AreEqual("eyes_half", eyes.sprite.name);
            drv.SetEyes(false); Assert.AreEqual("eyes_closed", eyes.sprite.name);
            drv.SetEyes("no_such_state"); Assert.AreEqual("eyes_closed", eyes.sprite.name);
            drv.SetEyes(true); Assert.AreEqual("eyes_open", eyes.sprite.name);
            drv.SetMouth("half"); Assert.AreEqual("mouth_half", mouth.sprite.name);
            drv.SetMouth(false); Assert.AreEqual("mouth_closed", mouth.sprite.name);
            // a blink passes through the half lids both ways
            face.Blink();
            var shown = new List<string>();
            for (int i = 0; i < 40; i++) { face.Step(1f / 60f); shown.Add(eyes.sprite.name); }
            CollectionAssert.AreEqual(new[] { "eyes_open", "eyes_half", "eyes_closed", "eyes_half", "eyes_open" }, Runs(shown), string.Join(" ", shown));
            // the mouth follows a level into closed / half / open, and a line is crossed only by more than its band
            face.mouthAttack = face.mouthRelease = 0f;
            string At(float level) { face.voiceLevel = level; face.Step(1f / 60f); return mouth.sprite.name; }
            Assert.AreEqual("mouth_closed", At(0.1f));
            Assert.AreEqual("mouth_half", At(0.4f));
            Assert.AreEqual("mouth_half", At(0.63f), "inside the band: no change");
            Assert.AreEqual("mouth_open", At(0.7f));
            Assert.AreEqual("mouth_open", At(0.57f), "inside the band: no change");
            Assert.AreEqual("mouth_half", At(0.5f));
            Assert.AreEqual("mouth_closed", At(0f));
            // the talk motion plays the mouth with no voice
            face.mouthAttack = 0.03f; face.mouthRelease = 0.09f;
            drv.motion = RigDriver2D.Motion.Talk;
            shown.Clear();
            for (int i = 0; i < 120; i++) { drv.Tick(1f / 60f); shown.Add(mouth.sprite.name); }
            Assert.Contains("mouth_open", shown);
            Assert.Contains("mouth_closed", shown);
            // an expression blends in as an offset and out again
            drv.motion = RigDriver2D.Motion.Idle;
            Assert.IsTrue(face.SetExpression("sleepy"));
            Assert.IsFalse(face.SetExpression("no_such_expression", 1f, false));
            for (int i = 0; i < 90; i++) face.Step(1f / 60f);
            Assert.AreEqual("eyes_half", eyes.sprite.name, "sleepy lids");
            Assert.Less(face.Current.angleY, -5f);
            face.SetExpression("sleepy", 0f);
            for (int i = 0; i < 90; i++) face.Step(1f / 60f);
            Assert.AreEqual("eyes_open", eyes.sprite.name);
        }

        [Test]
        public void FaceOffsetsDoNotAccumulateUnderMotionNone()
        {
            GameObject go = Spawn(_result.variant);
            var (drv, face) = Quiet(go);
            drv.motion = RigDriver2D.Motion.None;
            face.headSmooth = 0f;
            Assert.Greater(face.maxShift, 1f, "no shift to test with");
            Transform faceBone = Bone(go, "face"), neck = Bone(go, "neck"), chest = Bone(go, "chest"), hair = Bone(go, "hair_front_pivot");
            Vector3 face0 = faceBone.localPosition;
            Quaternion neck0 = neck.localRotation, chest0 = chest.localRotation, hair0 = hair.localRotation;
            float ppu = faceBone.GetComponentInParent<RigDriver2D>().GetComponentInChildren<SpriteRenderer>().sprite.pixelsPerUnit;
            face.angleX = 30f; face.angleZ = 30f;
            for (int i = 0; i < 200; i++)
            {
                drv.Tick(1f / 60f);
                Assert.AreEqual(face.maxShift / ppu, (faceBone.localPosition - face0).magnitude, 1e-4f, "the head turn adds up, frame " + i);
                Assert.AreEqual(face.tiltDegrees, Quaternion.Angle(neck0, neck.localRotation), 0.01f, "the tilt adds up, frame " + i);
                Assert.LessOrEqual(Quaternion.Angle(hair0, hair.localRotation), drv.springMaxAngle + 0.5f, "the spring winds up, frame " + i);
            }
            // along the root's x whatever the neck's turn: the face bone's world move has no y in it
            Vector3 moved = go.transform.InverseTransformVector(neck.TransformVector(faceBone.localPosition - face0));
            Assert.AreEqual(face.maxShift / ppu, moved.x, 1e-4f);
            Assert.AreEqual(0f, moved.y, 1e-4f);
            face.angleX = 0f; face.angleZ = 0f;
            for (int i = 0; i < 3; i++) drv.Tick(1f / 60f);
            Assert.Less((faceBone.localPosition - face0).magnitude, 1e-6f, "back where it was");
            Assert.Less(Quaternion.Angle(neck0, neck.localRotation), 1e-3f);
            // the driver's own offsets: one flush per frame, the same guard
            for (int i = 0; i < 10; i++) { drv.AddRot("chest", 2f); drv.AddRot("chest", 3f); drv.ApplyOffsets(); }
            Assert.AreEqual(5f, Quaternion.Angle(chest0, chest.localRotation), 0.01f, "two calls add up within a frame, frames do not");
            drv.ClearOffsets();
            Assert.Less(Quaternion.Angle(chest0, chest.localRotation), 1e-3f);
            // with a motion the pose is rebuilt each frame and the offset rides on it
            drv.motion = RigDriver2D.Motion.Idle;
            face.angleX = 30f;
            for (int i = 0; i < 30; i++) drv.Tick(1f / 60f);
            Assert.AreEqual(face.maxShift / ppu, (faceBone.localPosition - face0).magnitude, 1e-4f);
        }

        [Test]
        public void HairLagsAHeadTurnAndSwingsBack()
        {
            float Swing(float sway, out float settled)
            {
                GameObject go = Spawn(_result.variant);
                var (drv, face) = Quiet(go);
                drv.motion = RigDriver2D.Motion.None;
                face.hairSway = sway;
                Transform hair = Bone(go, "hair_front_pivot");
                for (int i = 0; i < 60; i++) drv.Tick(1f / 60f);
                Quaternion rest = hair.localRotation;
                face.angleX = 30f;
                float most = 0f;
                for (int i = 0; i < 300; i++)
                {
                    drv.Tick(1f / 60f);
                    most = Mathf.Max(most, Quaternion.Angle(rest, hair.localRotation));
                    Assert.LessOrEqual(Quaternion.Angle(rest, hair.localRotation), drv.springMaxAngle + 0.5f, "inside the clamp, frame " + i);
                }
                settled = Quaternion.Angle(rest, hair.localRotation);
                return most;
            }
            float still = Swing(0f, out float _);
            float swung = Swing(0.08f, out float settled);
            Assert.Greater(swung, 1f, "the turn leaves the hair behind");
            Assert.Greater(swung, still * 1.5f, "more than the carried pivot alone");
            Assert.Less(settled, 0.5f, "and it comes back to rest");
        }

        [Test]
        public void OldRigFileWithoutFaceStillRigsAndBlinks()
        {
            const string psb = Folder + "/Courier2D_old.psb";
            WriteWithRigFile(psb, "");
            AutoRig2D.Result r = AutoRig2D.Rig(psb, new AutoRig2D.Options());
            Assert.IsTrue(r.Ok, r.ToJson());
            Assert.IsTrue(r.faceDriver, "the variant has no FaceDriver2D: " + r.ToJson());
            // on this skeleton (the bag rides the wrist, beside the hip) the body lean goes over the
            // hole limit, which is reported and fails nothing
            Assert.IsTrue(r.notes.Any(n => n.Contains("face.bodyAngleX-10") && n.Contains("report only")), r.ToJson());
            Assert.AreEqual("layers", r.faceSource);
            var (drv, face) = Quiet(Spawn(r.variant));
            face.blink = true; face.blinkInterval = 0.5f; face.Restart();
            SpriteRenderer eyes = drv.eyes[0].GetComponent<SpriteRenderer>();
            var shown = new List<string>();
            for (int i = 0; i < 180; i++) { drv.Tick(1f / 60f); shown.Add(eyes.sprite.name); }
            List<string> runs = Runs(shown);
            int shut = runs.IndexOf("eyes_closed");
            Assert.GreaterOrEqual(shut, 1, "no blink in three seconds: " + string.Join(" ", runs));
            Assert.Greater(runs.LastIndexOf("eyes_open"), shut, "the eyes never open again: " + string.Join(" ", runs));
            Assert.AreEqual(0, face.parallax.Length, "no face bone in this rig file: nothing shifts");
            // a variant from before FaceDriver2D: the next run adds the component and says so
            GameObject root = PrefabUtility.LoadPrefabContents(r.variant);
            Object.DestroyImmediate(root.GetComponent<FaceDriver2D>());
            PrefabUtility.SaveAsPrefabAsset(root, r.variant);
            PrefabUtility.UnloadPrefabContents(root);
            Assert.IsNull(AssetDatabase.LoadAssetAtPath<GameObject>(r.variant).GetComponent<FaceDriver2D>());
            AutoRig2D.Result again = AutoRig2D.Rig(psb, new AutoRig2D.Options());
            Assert.IsTrue(again.Ok, again.ToJson());
            Assert.IsTrue(again.notes.Any(n => n.Contains("FaceDriver2D added")), again.ToJson());
            Assert.IsNotNull(AssetDatabase.LoadAssetAtPath<GameObject>(r.variant).GetComponent<FaceDriver2D>());
            AutoRig2D.Result third = AutoRig2D.Rig(psb, new AutoRig2D.Options());
            Assert.IsTrue(third.notes.Any(n => n.StartsWith("variant kept as it is")), third.ToJson());
        }

        [Test]
        public void FaceGatesPassTheFaceRigAndCatchAnIrisPushedOutside()
        {
            AutoRig2D.Result r = FaceRig();
            Assert.IsTrue(r.Ok, r.ToJson());
            Assert.AreEqual(2, r.faceGaze, "a pupil bone per iris: " + r.ToJson());
            Assert.LessOrEqual(r.irisOutside, AutoRig2D.MaxIrisOutside, r.ToJson());
            Assert.AreEqual(0, r.closedIris, r.ToJson());
            Assert.GreaterOrEqual(r.featureInside, AutoRig2D.MinFeatureInside, r.ToJson());
            Assert.That(r.faceStep, Is.GreaterThan(0f).And.LessThan(20f), "face.step: " + r.ToJson());
            Assert.Greater(r.faceHoles.Count, 10, r.ToJson());
            // the gaze really moves the iris, inside the white
            GameObject go = Spawn(r.variant);
            var (_, face) = Quiet(go);
            Transform pupil = Bone(go, "pupil_L");
            Vector3 at = pupil.position;
            face.Pose(new FaceDriver2D.Values { eyeOpen = 1f, eyeBallX = 1f });
            float ppu = go.GetComponentInChildren<SpriteRenderer>().sprite.pixelsPerUnit;
            Assert.AreEqual(face.gaze[0].rx, (pupil.position.x - at.x) * ppu, 0.01f);
            Assert.Greater(face.gaze[0].rx, 1f);
            // a gaze travel too long for the eye: the iris leaves the opening onto the skin
            float[] rx = Travel(r.variant, 14f);
            try
            {
                AutoRig2D.Result bad = AutoRig2D.PoseCheck(FacePsb);
                Assert.Greater(bad.irisOutside, AutoRig2D.MaxIrisOutside, bad.ToJson());
                Assert.IsTrue((AutoRig2D.FaceGatesFail ? bad.problems : bad.notes).Any(p => p.Contains("face.iris_inside")), bad.ToJson());
                Assert.AreEqual(AutoRig2D.FaceGatesFail, !bad.Ok);
                Assert.IsFalse(bad.problems.Any(p => p.StartsWith("pose gate")), "only face gates fail: " + bad.ToJson());
            }
            finally { Travel(r.variant, 0f, rx); }
            Assert.IsTrue(AutoRig2D.PoseCheck(FacePsb).Ok, "the variant was not put back");
        }

        // sets every gaze travel of a variant (or puts `back` back); returns what it was
        static float[] Travel(string variant, float rx, float[] back = null)
        {
            GameObject root = PrefabUtility.LoadPrefabContents(variant);
            var fd = root.GetComponent<FaceDriver2D>();
            float[] was = fd.gaze.Select(g => g.rx).ToArray();
            for (int i = 0; i < fd.gaze.Length; i++) fd.gaze[i].rx = back != null ? back[i] : rx;
            PrefabUtility.SaveAsPrefabAsset(root, variant);
            PrefabUtility.UnloadPrefabContents(root);
            return was;
        }

        [Test]
        public void ClosedLidsThatLeaveTheIrisShowingAreCaught()
        {
            // closed lids drawn as a thin line, as a careless split leaves them: the iris shows round it
            const string psb = Folder + "/Courier2D_thin.psb";
            File.WriteAllBytes(psb, SyntheticPsb.Courier(W, H, true, true));
            AssetDatabase.ImportAsset(psb, ImportAssetOptions.ForceSynchronousImport);
            AutoRig2D.Result r = AutoRig2D.Rig(psb, new AutoRig2D.Options());
            Assert.Greater(r.closedIris, 0, r.ToJson());
            Assert.IsTrue((AutoRig2D.FaceGatesFail ? r.problems : r.notes).Any(p => p.Contains("face.closed_hides_iris")), r.ToJson());
            Assert.IsFalse(r.problems.Any(p => p.StartsWith("pose gate")), "only the face gate fails: " + r.ToJson());
        }

        [Test]
        public void FaceBlockIsReadAndItsBonesRenamed()
        {
            const string json = "{\"schema\":\"rig2d/1\",\"width\":200,\"height\":320,\"y_down\":true,\"view\":\"front\",\"bones\":[" +
                "{\"name\":\"hips\",\"parent\":\"\",\"hx\":100,\"hy\":175,\"tx\":100,\"ty\":134}," +
                "{\"name\":\"head\",\"parent\":\"hips\",\"hx\":100,\"hy\":77,\"tx\":100,\"ty\":16}," +
                "{\"name\":\"face\",\"parent\":\"head\",\"hx\":100,\"hy\":52,\"tx\":100,\"ty\":46}," +
                "{\"name\":\"hair\",\"parent\":\"head\",\"hx\":100,\"hy\":20,\"tx\":100,\"ty\":32}," +
                "{\"name\":\"hair_back\",\"parent\":\"head\",\"hx\":100,\"hy\":30,\"tx\":100,\"ty\":70}," +
                "{\"name\":\"head_fwd\",\"parent\":\"head\",\"hx\":100,\"hy\":50,\"tx\":100,\"ty\":40}," +
                "{\"name\":\"hair_fwd\",\"parent\":\"hair\",\"hx\":100,\"hy\":20,\"tx\":100,\"ty\":30}," +
                "{\"name\":\"hair_back_fwd\",\"parent\":\"hair_back\",\"hx\":100,\"hy\":30,\"tx\":100,\"ty\":40}," +
                "{\"name\":\"pupil_L\",\"parent\":\"face\",\"hx\":112,\"hy\":42,\"tx\":112,\"ty\":39}]," +
                "\"face\":{\"head_w\":64,\"max_shift\":3.8,\"parallax\":[{\"bone\":\"face\",\"k\":1},{\"bone\":\"hair\",\"k\":1.4}," +
                "{\"bone\":\"hair_back\",\"k\":-0.6},{\"bone\":\"head_fwd\",\"k\":1}],\"gaze\":[{\"bone\":\"pupil_L\",\"rx\":3,\"ry\":2}]}}";
            var problems = new List<string>();
            Assert.IsTrue(Rig2DLayout.ReadRigJson(json, out Rig2DLayout.RigFile rig, problems), string.Join("; ", problems));
            Assert.IsNotNull(rig.face);
            Assert.AreEqual("rig.json", rig.face.source);
            Assert.AreEqual(64f, rig.face.headW, 1e-4f);
            Assert.AreEqual(3.8f, rig.face.maxShift, 1e-4f);
            Assert.AreEqual(("pupil_L", 3f, 2f), rig.face.gaze[0]);
            var notes = new List<string>();
            Rig2DLayout.NormalizeBoneNames(rig.bones, rig.parts, new[] { "head", "hair_front", "hair_back", "eyes_open", "iris_L" }, notes, rig.face);
            CollectionAssert.AreEqual(new[] { "face", "hair_front_pivot", "hair_back_pivot", "head_fwd" }, rig.face.parallax.Select(p => p.bone).ToList());
            CollectionAssert.AreEqual(new[] { 1f, 1.4f, -0.6f, 1f }, rig.face.parallax.Select(p => p.k).ToList());
            Assert.AreEqual("hair_front_pivot", rig.bones.First(b => b.name == "hair_fwd").parent);
            // the swinging bones are springs; the depth bones only shift
            Assert.IsTrue(Rig2DLayout.IsSpring("hair_front_pivot") && Rig2DLayout.IsSpring("hair_back_pivot"));
            Assert.IsFalse(Rig2DLayout.IsSpring("hair_fwd") || Rig2DLayout.IsSpring("hair_back_fwd") || Rig2DLayout.IsSpring("head_fwd"));
            // a layer that takes a bone's name renames the bone, and the block follows
            Assert.IsTrue(Rig2DLayout.ReadRigJson(json, out rig, problems = new List<string>()));
            Rig2DLayout.NormalizeBoneNames(rig.bones, rig.parts, new[] { "face" }, notes, rig.face);
            Assert.AreEqual("face_bone", rig.face.parallax[0].bone);
            // a file with no block reads as before; a block naming a bone the file lacks is refused
            Assert.IsTrue(Rig2DLayout.ReadRigJson(json.Substring(0, json.IndexOf(",\"face\":{")) + "}", out rig, problems = new List<string>()));
            Assert.IsNull(rig.face);
            Assert.IsFalse(Rig2DLayout.ReadRigJson(json.Replace("\"bone\":\"head_fwd\"", "\"bone\":\"neck_fwd\""), out _, problems = new List<string>()));
            Assert.IsTrue(problems.Any(p => p.Contains("face names a missing bone neck_fwd")), string.Join("; ", problems));
            // lids and sway rows follow the renames too; a row naming a bone the file lacks is refused
            string more = json.Replace("\"gaze\":[{", "\"lids\":[{\"bone\":\"pupil_L\",\"dx\":0,\"dy\":5}],\"gaze\":[{");
            more = more.Substring(0, more.Length - 1) + ",\"sway\":[{\"bone\":\"hair\",\"deg\":1.5,\"period\":2.9,\"spring\":true,\"gravity\":0.5},{\"bone\":\"head_fwd\",\"deg\":2}]}";
            Assert.IsTrue(Rig2DLayout.ReadRigJson(more, out rig, problems = new List<string>()), string.Join("; ", problems));
            Rig2DLayout.NormalizeBoneNames(rig.bones, rig.parts, new[] { "head", "hair_front", "pupil_L" }, notes, rig.face, rig.sway);
            Assert.AreEqual(("pupil_L_bone", 0f, 5f), rig.face.lids[0]);
            Assert.AreEqual("hair_front_pivot", rig.sway[0].bone);
            Assert.IsTrue(rig.sway[0].spring && Mathf.Approximately(rig.sway[0].gravity, 0.5f) && Mathf.Approximately(rig.sway[0].period, 2.9f));
            Assert.IsTrue(!rig.sway[1].spring && rig.sway[1].gravity < 0f && Mathf.Approximately(rig.sway[1].deg, 2f));
            Assert.IsFalse(Rig2DLayout.ReadRigJson(more.Replace("{\"bone\":\"head_fwd\",\"deg\":2}", "{\"bone\":\"elbow\",\"deg\":2}"), out _, problems = new List<string>()));
            Assert.IsTrue(problems.Any(p => p.Contains("sway names a missing bone elbow")), string.Join("; ", problems));
            Assert.IsTrue(Rig2DLayout.IsFace("lid_L") && !Rig2DLayout.IsSpring("lid_L"));
            // the new face layers: an iris rides its own pupil bone, and no side token is a swap state
            Assert.IsTrue(Rig2DLayout.IsFace("iris_L") && Rig2DLayout.IsFace("eye_white_R") && Rig2DLayout.IsIris("iris_near"));
            var groups = Rig2DLayout.SwapGroups(new[] { "eyes_open", "eyes_half", "eyes_closed", "iris_L", "iris_R", "eye_white_L", "eye_white_R", "mouth_closed", "mouth_half", "mouth_open", "hair_back" });
            CollectionAssert.AreEquivalent(new[] { "eyes", "mouth" }, groups.Keys.ToList());
            CollectionAssert.AreEquivalent(new[] { "open", "half", "closed" }, groups["eyes"].Select(x => x.label).ToList());
        }

        [Test]
        public void RigFileFaceBlockDrivesAPartWithThreeBones()
        {
            // a rig file with a face block, a depth bone and a hair part that lists four bones (out
            // of skeleton order, one of them unused) with two weights per vertex, as a splitter
            // writes them for a head turn by depth
            const string psb = Folder + "/Courier2D_depth.psb";
            string Row(string n, string parent, float hx, float hy, float tx, float ty) =>
                $"{{\"name\":\"{n}\",\"parent\":\"{parent}\",\"hx\":{hx},\"hy\":{H - hy},\"tx\":{tx},\"ty\":{H - ty}}}";
            WriteWithRigFile(psb,
                ",\"parts\":[{\"name\":\"hair_front\",\"bones\":[\"hair_fwd\",\"hair\",\"face\",\"head\"],\"verts\":[69,13,131,13,131,35,69,35]," +
                "\"indices\":[0,1,2,0,2,3],\"bw\":[3,0.5,0,0.5, 1,0.7,0,0.3, 3,1,1,0, 1,0.6,3,0.4]}]," +
                "\"face\":{\"head_w\":64,\"max_shift\":4,\"parallax\":[{\"bone\":\"face\",\"k\":1},{\"bone\":\"hair\",\"k\":1.4},{\"bone\":\"hair_fwd\",\"k\":1}],\"gaze\":[]}",
                Row("face", "head", 100, 268, 100, 274), Row("hair", "head", 100, 302, 100, 288), Row("hair_fwd", "hair", 100, 302, 100, 292));
            AutoRig2D.Result r = AutoRig2D.Rig(psb, new AutoRig2D.Options());
            Assert.IsTrue(r.Ok, r.ToJson());
            Assert.AreEqual("rig.json", r.faceSource);
            Assert.AreEqual(3, r.faceParallax);
            Assert.IsTrue(r.parts.Any(p => p.StartsWith("hair_front: hair_fwd+hair_front_pivot+face+neck v4 ")), "the rig file's mesh was not kept: " + r.ToJson());
            GameObject go = Spawn(r.variant);
            var (drv, face) = Quiet(go);
            CollectionAssert.AreEqual(new[] { "face", "hair_front_pivot", "hair_fwd" }, face.parallax.Select(p => p.bone).ToList(), "the block's bones follow the renames");
            Assert.AreEqual(4f, face.maxShift, 1e-4f);
            Assert.IsFalse(drv.springBones.Any(t => t.name == "hair_fwd"), "a depth bone is not a spring");
            Assert.IsTrue(drv.springBones.Any(t => t.name == "hair_front_pivot"));
            SpriteSkin hair = go.GetComponentsInChildren<SpriteSkin>().First(k => k.name == "hair_front");
            Assert.AreEqual(SpriteSkinState.Ready, AutoRig2D.SkinState(hair));
            // the sprite's own bone list runs parents first, whatever order the part listed them in
            CollectionAssert.AreEqual(new[] { "neck", "face", "hair_front_pivot", "hair_fwd" }, hair.boneTransforms.Select(t => t.name).ToList());
            Sprite hairSprite = hair.GetComponent<SpriteRenderer>().sprite;
            Vector3[] at = hairSprite.GetVertexAttribute<Vector3>(VertexAttribute.Position).ToArray();
            BoneWeight[] bws = hairSprite.GetVertexAttribute<BoneWeight>(VertexAttribute.BlendWeight).ToArray();
            Assert.AreEqual(4, bws.Length);
            // each vertex keeps its two weights on the bones the file named: the top left one (image
            // 69,13) is half neck, half hair_fwd
            int topLeft = Enumerable.Range(0, 4).OrderBy(i => at[i].x - at[i].y).First();
            var names = new Dictionary<string, float>();
            void Add(int bone, float w) { if (w > 0f) names[hair.boneTransforms[bone].name] = w; }
            Add(bws[topLeft].boneIndex0, bws[topLeft].weight0); Add(bws[topLeft].boneIndex1, bws[topLeft].weight1);
            Add(bws[topLeft].boneIndex2, bws[topLeft].weight2); Add(bws[topLeft].boneIndex3, bws[topLeft].weight3);
            CollectionAssert.AreEquivalent(new[] { "neck", "hair_fwd" }, names.Keys.ToList());
            Assert.AreEqual(0.5f, names["neck"], 1e-3f);
            foreach (BoneWeight b in hair.GetComponent<SpriteRenderer>().sprite.GetVertexAttribute<BoneWeight>(VertexAttribute.BlendWeight).ToArray())
                Assert.AreEqual(1f, b.weight0 + b.weight1 + b.weight2 + b.weight3, 1e-3f);
            // the head turned to +30: face 4 px, hair pivot 5.6 px, the depth bone 4 px more; each
            // vertex moves by its two weights of those
            float ppu = hairSprite.pixelsPerUnit;
            Vector2[] rest = PoseRaster2D.Skin(hair);
            float faceX = Bone(go, "face").position.x;
            face.Pose(new FaceDriver2D.Values { eyeOpen = 1f, angleX = 30f });
            Vector2[] turned = PoseRaster2D.Skin(hair);
            Assert.AreEqual(4, rest.Length);
            float[] moved = rest.Select((p, i) => (turned[i].x - p.x) * ppu).OrderBy(x => x).ToArray();
            float[] want = { 0f, 0.6f * 5.6f, 0.5f * 9.6f, 0.7f * 5.6f + 0.3f * 9.6f };
            for (int i = 0; i < 4; i++) Assert.AreEqual(want[i], moved[i], 0.05f, "vertex moves (px): " + string.Join(", ", moved));
            for (int i = 0; i < 4; i++) Assert.AreEqual(0f, (turned[i].y - rest[i].y) * ppu, 0.05f);
            Assert.AreEqual(4f, (Bone(go, "face").position.x - faceX) * ppu, 0.05f, "the face bone shifts by max_shift");
        }

        [Test]
        public void LidLowersWithEyeOpenAndSwayTurnsABoneWithItsOwnGravity()
        {
            // a rig file with a lid bone in its face block and two sway rows: a bone the idle turns
            // (a held prop) and a bone on a spring that stands sideways with no gravity of its own
            const string psb = Folder + "/Courier2D_lid.psb";
            string Row(string n, string parent, float hx, float hy, float tx, float ty) =>
                $"{{\"name\":\"{n}\",\"parent\":\"{parent}\",\"hx\":{hx},\"hy\":{H - hy},\"tx\":{tx},\"ty\":{H - ty}}}";
            WriteWithRigFile(psb,
                ",\"parts\":[{\"name\":\"hair_front\",\"bones\":[\"face\",\"lid_L\",\"racket\",\"stand\"],\"verts\":[69,13,131,13,131,35,69,35]," +
                "\"indices\":[0,1,2,0,2,3],\"bw\":[0,1,1,0, 0,1,1,0, 0,0.9,1,0.1, 0,0.9,1,0.1]}]," +
                "\"face\":{\"head_w\":64,\"max_shift\":4,\"parallax\":[{\"bone\":\"face\",\"k\":1}],\"gaze\":[]," +
                "\"lids\":[{\"bone\":\"lid_L\",\"dx\":0,\"dy\":6}]}," +
                "\"sway\":[{\"bone\":\"racket\",\"deg\":3,\"period\":2,\"phase\":0},{\"bone\":\"stand\",\"deg\":0,\"spring\":true,\"gravity\":0}]",
                Row("face", "head", 100, 268, 100, 274), Row("lid_L", "face", 100, 280, 100, 286),
                Row("racket", "chest", 130, 200, 170, 200), Row("stand", "chest", 70, 200, 30, 200));
            AutoRig2D.Result r = AutoRig2D.Rig(psb, new AutoRig2D.Options());
            Assert.IsTrue(r.Ok, r.ToJson());
            Assert.AreEqual(1, r.faceLids);
            GameObject go = Spawn(r.variant);
            var (drv, face) = Quiet(go);
            // the lid: at rest with the eye open, lower as it closes, home again once the drawn
            // closed state shows
            Transform lid = Bone(go, "lid_L");
            float ppu = go.GetComponentsInChildren<SpriteRenderer>(true).First(x => x.sprite != null).sprite.pixelsPerUnit;
            face.Pose(FaceDriver2D.Values.Rest);
            float y0 = lid.position.y;
            float Down(float open) { face.Pose(new FaceDriver2D.Values { eyeOpen = open }); return (y0 - lid.position.y) * ppu; }
            Assert.AreEqual(0f, Down(1f), 0.05f);
            float d8 = Down(0.8f), d6 = Down(0.6f);
            Assert.AreEqual(2.4f, d8, 0.1f, "eyeOpen 0.8 lowers the lid 0.4 of its travel");
            Assert.AreEqual(4.8f, d6, 0.1f, "eyeOpen 0.6 lowers the lid 0.8 of its travel");
            Assert.AreEqual(0f, Down(0f), 0.05f, "closed: the drawn state shows and the lid is home");
            Assert.AreEqual("closed", drv.EyesLabel);
            face.Pose(FaceDriver2D.Values.Rest);
            // the sway rows: one turns with the idle, one is a spring with no gravity
            Assert.AreEqual(1, drv.sways.Length);
            Assert.AreEqual("racket", drv.sways[0].bone);
            int si = System.Array.FindIndex(drv.springBones, t => t.name == "stand");
            Assert.GreaterOrEqual(si, 0, "a sway row with spring gives a spring bone");
            Assert.AreEqual(0f, drv.SpringGravity(si), 1e-6f);
            Assert.AreEqual(drv.springGravity, drv.SpringGravity(drv.springBones.Length), 1e-6f, "a spring bone with no gravity of its own keeps the driver's");
            Transform racket = Bone(go, "racket"), stand = Bone(go, "stand");
            Quaternion rest = racket.localRotation;
            drv.motion = RigDriver2D.Motion.Idle;
            drv.Evaluate(0.5f);                                   // a quarter of its 2 s period
            Assert.AreEqual(3f, Quaternion.Angle(rest, racket.localRotation), 0.05f);
            drv.Evaluate(1f);
            Assert.AreEqual(0f, Quaternion.Angle(rest, racket.localRotation), 0.05f);
            float Sag()
            {
                float a = 0f;
                for (int f = 0; f < 240; f++)
                {
                    drv.Evaluate(4f);
                    Quaternion animated = stand.rotation;
                    drv.StepSprings(1f / 60f);
                    a = Quaternion.Angle(animated, stand.rotation);
                }
                return a;
            }
            float still = Sag();
            Assert.Less(still, 0.05f, "a spring with no gravity stays where the pose puts it");
            drv.springGravities[si] = -1f;                        // back to the driver's own: it hangs
            Assert.Greater(Sag(), still + 0.3f, "the driver's gravity pulls a sideways bone down");
        }

        [Test]
        public void CompositeUnionEqualsTheUnorderedRaster()
        {
            // the pose gate's numbers come from the union of the ordered composite: it is, cell for
            // cell, what one unordered pass over the same triangles draws, at rest and posed
            GameObject go = Spawn(_result.variant);
            var drv = go.GetComponent<RigDriver2D>();
            drv.Bind();
            Texture2D tex = Readable();
            SpriteSkin[] skins = go.GetComponentsInChildren<SpriteSkin>().Where(k => k.GetComponent<SpriteRenderer>().sprite != null).ToArray();
            float ppu = skins[0].GetComponent<SpriteRenderer>().sprite.pixelsPerUnit;
            Vector2 offset = new Vector2(W, H) * 0.5f;
            int x0 = -W / 2, y0 = -H / 2, w = 2 * W, h = 2 * H;
            foreach (string pose in new[] { "rest", "armup", "combo" })
            {
                drv.ResetPose();
                if (pose != "rest") drv.PoseArmUp();
                if (pose == "combo") { drv.PoseHeadTurn(); drv.PoseCrouch(); }
                List<PoseRaster2D.Layer> layers = PoseRaster2D.Layers(skins, ppu, offset);
                var tris = new List<PoseRaster2D.Tri>();
                foreach (SpriteSkin sk in skins) tris.AddRange(PoseRaster2D.Layers(new[] { sk }, ppu, offset)[0].tris);   // the skins' own order
                foreach (Texture2D t in new[] { tex, null })
                {
                    PoseRaster2D.Frame f = PoseRaster2D.Composite(layers, t, x0, y0, w, h);
                    bool[] union = f.Union(), flat = Unordered(tris, t, x0, y0, w, h);
                    int on = 0;
                    for (int i = 0; i < union.Length; i++) { if (union[i] != flat[i]) Assert.Fail($"{pose}: cell {i % w},{i / w} differs"); if (union[i]) on++; }
                    Assert.Greater(on, 5000, pose + ": nothing drawn");
                    // each cell's layer is the frontmost that draws it
                    for (int l = 0; l < layers.Count; l++)
                    {
                        bool[] own = PoseRaster2D.Own(layers[l], t, x0, y0, w, h);
                        for (int i = 0; i < own.Length; i++)
                        {
                            if (f.top[i] == l) Assert.IsTrue(own[i], $"{pose}: {layers[l].name} is on top of a cell it does not draw");
                            else if (own[i]) Assert.Greater(f.top[i], l, $"{pose}: {layers[l].name} is hidden by a layer behind it");
                        }
                    }
                }
                // the eyes are drawn over the head
                Assert.Less(layers.FindIndex(l => l.name == "head"), layers.FindIndex(l => l.name == "eyes_open"));
            }
            Assert.AreEqual(PoseRaster2D.ClosingGain(new bool[9], 3, 3), 0);
        }

        // one pass over the triangles in the order given, a cell on once any triangle draws it
        static bool[] Unordered(List<PoseRaster2D.Tri> tris, Texture2D tex, int x0, int y0, int W, int H)
        {
            var on = new bool[W * H];
            foreach (var tr in tris)
            {
                float den = (tr.b.y - tr.c.y) * (tr.a.x - tr.c.x) + (tr.c.x - tr.b.x) * (tr.a.y - tr.c.y);
                if (Mathf.Abs(den) < 1e-9f) continue;
                int xa = Mathf.Max(0, Mathf.FloorToInt(Mathf.Min(tr.a.x, Mathf.Min(tr.b.x, tr.c.x))) - x0), xb = Mathf.Min(W - 1, Mathf.CeilToInt(Mathf.Max(tr.a.x, Mathf.Max(tr.b.x, tr.c.x))) - x0);
                int ya = Mathf.Max(0, Mathf.FloorToInt(Mathf.Min(tr.a.y, Mathf.Min(tr.b.y, tr.c.y))) - y0), yb = Mathf.Min(H - 1, Mathf.CeilToInt(Mathf.Max(tr.a.y, Mathf.Max(tr.b.y, tr.c.y))) - y0);
                for (int y = ya; y <= yb; y++)
                    for (int x = xa; x <= xb; x++)
                    {
                        if (on[y * W + x]) continue;
                        float px = x0 + x + 0.5f, py = y0 + y + 0.5f;
                        float l1 = ((tr.b.y - tr.c.y) * (px - tr.c.x) + (tr.c.x - tr.b.x) * (py - tr.c.y)) / den;
                        float l2 = ((tr.c.y - tr.a.y) * (px - tr.c.x) + (tr.a.x - tr.c.x) * (py - tr.c.y)) / den;
                        float l3 = 1f - l1 - l2;
                        if (l1 < -1e-4f || l2 < -1e-4f || l3 < -1e-4f) continue;
                        Vector2 u = l1 * tr.ua + l2 * tr.ub + l3 * tr.uc;
                        if (tex == null || tex.GetPixelBilinear(u.x, u.y).a >= 0.5f) on[y * W + x] = true;
                    }
            }
            return on;
        }

        [Test]
        public void NormalMapIsRepackedToTheAtlasLayout()
        {
            // a normal map over the document whose red is the pixel's x and green half its y: after
            // the repack every sprite's atlas rectangle holds the texels of its own layer
            const string psb = Folder + "/Courier2D_lit.psb";
            string normal = Folder + "/Courier2D_lit.normal.png";
            File.WriteAllBytes(psb, SyntheticPsb.Courier(W, H));
            AssetDatabase.ImportAsset(psb, ImportAssetOptions.ForceSynchronousImport);
            var doc = new Texture2D(W, H, TextureFormat.RGBA32, false, true);
            var px = new Color32[W * H];
            for (int y = 0; y < H; y++) for (int x = 0; x < W; x++) px[y * W + x] = new Color32((byte)x, (byte)(y / 2), 255, 255);
            doc.SetPixels32(px);
            File.WriteAllBytes(normal, doc.EncodeToPNG());
            Object.DestroyImmediate(doc);
            AutoRig2D.Result r = AutoRig2D.Rig(psb, new AutoRig2D.Options { normals = normal });
            Assert.IsTrue(r.Ok, r.ToJson());
            Assert.IsNotNull(r.normals, r.ToJson());
            var packed = new Texture2D(2, 2, TextureFormat.RGBA32, false, true);
            _madeObjects.Add(packed);
            Assert.IsTrue(packed.LoadImage(File.ReadAllBytes(r.normals)));
            var f = new SpriteDataProviderFactories();
            f.Init();
            var dp = f.GetSpriteEditorDataProviderFromObject(AssetImporter.GetAtPath(psb));
            dp.InitSpriteEditorDataProvider();
            var cd = dp.GetDataProvider<UnityEditor.U2D.Animation.ICharacterDataProvider>().GetCharacterData();
            Sprite[] sprites = AssetDatabase.LoadAllAssetsAtPath(psb).OfType<Sprite>().ToArray();
            Assert.AreEqual(SyntheticPsb.LayerCount, sprites.Length);
            Assert.AreEqual(sprites[0].texture.width, packed.width, "the normal atlas is the size of the sprite atlas");
            Assert.AreEqual(sprites[0].texture.height, packed.height);
            int checkedTexels = 0;
            foreach (SpriteRect rect in dp.GetSpriteRects())
            {
                Sprite s = sprites.First(x => x.name == rect.name);
                var secondary = new SecondarySpriteTexture[s.GetSecondaryTextureCount()];
                s.GetSecondaryTextures(secondary);
                Assert.IsTrue(secondary.Any(t => t.name == "_NormalMap" && t.texture != null), rect.name + " has no _NormalMap");
                RectInt d = cd.parts.First(p => p.spriteId == rect.spriteID.ToString()).spritePosition;
                Assert.AreEqual(d.width, Mathf.RoundToInt(s.textureRect.width), rect.name);
                // the sprite's own texture rectangle (what its UVs address), corner to corner
                foreach (var (ox, oy) in new[] { (0, 0), (d.width - 1, 0), (0, d.height - 1), (d.width - 1, d.height - 1), (d.width / 2, d.height / 2) })
                {
                    Color32 n = packed.GetPixel(Mathf.RoundToInt(s.textureRect.x) + ox, Mathf.RoundToInt(s.textureRect.y) + oy);
                    Assert.AreEqual((byte)(d.x + ox), n.r, $"{rect.name} texel {ox},{oy}: x");
                    Assert.AreEqual((byte)((d.y + oy) / 2), n.g, $"{rect.name} texel {ox},{oy}: y");
                    checkedTexels++;
                }
            }
            Assert.AreEqual(5 * SyntheticPsb.LayerCount, checkedTexels);
            // a map of another size is refused
            var small = new Texture2D(8, 8, TextureFormat.RGBA32, false, true);
            File.WriteAllBytes(normal, small.EncodeToPNG());
            Object.DestroyImmediate(small);
            AutoRig2D.Result bad = AutoRig2D.Rig(psb, new AutoRig2D.Options { normals = normal });
            Assert.IsTrue(bad.problems.Any(p => p.Contains("the document is")), bad.ToJson());
        }

        static Texture2D Readable()
        {
            var f = new SpriteDataProviderFactories();
            f.Init();
            var dp = f.GetSpriteEditorDataProviderFromObject(AssetImporter.GetAtPath(Psb));
            dp.InitSpriteEditorDataProvider();
            return dp.GetDataProvider<ITextureDataProvider>().GetReadableTexture2D();
        }

        // ------------------------------------------------------------------ CPU skinning raster

        /// <summary>Every SpriteSkin skinned on the CPU (bone localToWorld × bind pose, as SpriteSkin
        /// does), rasterised at one cell per pixel and masked by the sprite's own alpha.</summary>
        sealed class Raster
        {
            public bool[] on; public int w, h; public Vector2 min; public float cell;

            public static Raster Of(GameObject root, Texture2D tex, float ppu)
            {
                var tris = new List<(Vector2 a, Vector2 b, Vector2 c, Vector2 ua, Vector2 ub, Vector2 uc)>();
                foreach (SpriteSkin sk in root.GetComponentsInChildren<SpriteSkin>())
                {
                    Sprite s = sk.GetComponent<SpriteRenderer>().sprite;
                    // copied at once: each accessor's native view is only valid until the next call
                    Vector3[] pos = s.GetVertexAttribute<Vector3>(VertexAttribute.Position).ToArray();
                    BoneWeight[] bw = s.GetVertexAttribute<BoneWeight>(VertexAttribute.BlendWeight).ToArray();
                    Vector2[] uv = s.GetVertexAttribute<Vector2>(VertexAttribute.TexCoord0).ToArray();
                    Matrix4x4[] bind = s.GetBindPoses().ToArray();
                    ushort[] idx = s.GetIndices().ToArray();
                    Transform[] bones = sk.boneTransforms;
                    var world = new Vector2[pos.Length];
                    for (int v = 0; v < pos.Length; v++)
                    {
                        BoneWeight q = bw[v];
                        Vector3 p = Vector3.zero;
                        p += q.weight0 * (bones[q.boneIndex0].localToWorldMatrix * bind[q.boneIndex0]).MultiplyPoint3x4(pos[v]);
                        p += q.weight1 * (bones[q.boneIndex1].localToWorldMatrix * bind[q.boneIndex1]).MultiplyPoint3x4(pos[v]);
                        p += q.weight2 * (bones[q.boneIndex2].localToWorldMatrix * bind[q.boneIndex2]).MultiplyPoint3x4(pos[v]);
                        p += q.weight3 * (bones[q.boneIndex3].localToWorldMatrix * bind[q.boneIndex3]).MultiplyPoint3x4(pos[v]);
                        world[v] = p;
                    }
                    for (int t = 0; t + 2 < idx.Length; t += 3)
                        tris.Add((world[idx[t]], world[idx[t + 1]], world[idx[t + 2]], uv[idx[t]], uv[idx[t + 1]], uv[idx[t + 2]]));
                }
                var r = new Raster { cell = 1f / ppu };
                // a fixed window around the root, wide enough for a raised arm
                r.min = (Vector2)root.transform.position - new Vector2(W, H) * r.cell;
                r.w = 3 * W; r.h = 3 * H;
                r.on = new bool[r.w * r.h];
                foreach (var tr in tris)
                {
                    Vector2 lo = Vector2.Min(tr.a, Vector2.Min(tr.b, tr.c)), hi = Vector2.Max(tr.a, Vector2.Max(tr.b, tr.c));
                    int x0 = Mathf.Max(0, Mathf.FloorToInt((lo.x - r.min.x) / r.cell)), x1 = Mathf.Min(r.w - 1, Mathf.CeilToInt((hi.x - r.min.x) / r.cell));
                    int y0 = Mathf.Max(0, Mathf.FloorToInt((lo.y - r.min.y) / r.cell)), y1 = Mathf.Min(r.h - 1, Mathf.CeilToInt((hi.y - r.min.y) / r.cell));
                    float den = (tr.b.y - tr.c.y) * (tr.a.x - tr.c.x) + (tr.c.x - tr.b.x) * (tr.a.y - tr.c.y);
                    if (Mathf.Abs(den) < 1e-12f) continue;
                    for (int y = y0; y <= y1; y++)
                        for (int x = x0; x <= x1; x++)
                        {
                            if (r.on[y * r.w + x]) continue;
                            Vector2 p = r.min + new Vector2(x + 0.5f, y + 0.5f) * r.cell;
                            float l1 = ((tr.b.y - tr.c.y) * (p.x - tr.c.x) + (tr.c.x - tr.b.x) * (p.y - tr.c.y)) / den;
                            float l2 = ((tr.c.y - tr.a.y) * (p.x - tr.c.x) + (tr.a.x - tr.c.x) * (p.y - tr.c.y)) / den;
                            float l3 = 1f - l1 - l2;
                            if (l1 < -1e-4f || l2 < -1e-4f || l3 < -1e-4f) continue;
                            Vector2 u = l1 * tr.ua + l2 * tr.ub + l3 * tr.uc;
                            if (tex.GetPixelBilinear(u.x, u.y).a > 0.5f) r.on[y * r.w + x] = true;
                        }
                }
                return r;
            }

            /// <summary>Background cells that the outside cannot reach (4-connected).</summary>
            public bool[] Enclosed()
            {
                var seen = new bool[on.Length];
                var q = new Queue<int>();
                for (int x = 0; x < w; x++) { Seed(x, 0); Seed(x, h - 1); }
                for (int y = 0; y < h; y++) { Seed(0, y); Seed(w - 1, y); }
                void Seed(int x, int y) { int i = y * w + x; if (!on[i] && !seen[i]) { seen[i] = true; q.Enqueue(i); } }
                while (q.Count > 0)
                {
                    int i = q.Dequeue(), x = i % w, y = i / w;
                    if (x > 0) Seed(x - 1, y);
                    if (x < w - 1) Seed(x + 1, y);
                    if (y > 0) Seed(x, y - 1);
                    if (y < h - 1) Seed(x, y + 1);
                }
                var enclosed = new bool[on.Length];
                for (int i = 0; i < on.Length; i++) enclosed[i] = !on[i] && !seen[i];
                return enclosed;
            }

            public float DiskCoverage(Vector2 c, float radius)
            {
                int hit = 0, all = 0;
                int r = Mathf.CeilToInt(radius / cell);
                int cx = Mathf.FloorToInt((c.x - min.x) / cell), cy = Mathf.FloorToInt((c.y - min.y) / cell);
                for (int y = cy - r; y <= cy + r; y++)
                    for (int x = cx - r; x <= cx + r; x++)
                    {
                        if (x < 0 || y < 0 || x >= w || y >= h) continue;
                        Vector2 p = min + new Vector2(x + 0.5f, y + 0.5f) * cell;
                        if ((p - c).sqrMagnitude > radius * radius) continue;
                        all++;
                        if (on[y * w + x]) hit++;
                    }
                return all == 0 ? 0f : hit / (float)all;
            }
        }

        // ------------------------------------------------------------------ the synthetic PSB

        /// <summary>A front-facing courier in flat shapes, one layer per part, overlapping at every
        /// joint, written as an 8-bit RGB PSB (version 2) with transparency, raw channels.</summary>
        static class SyntheticPsb
        {
            public const int LayerCount = 17;

            delegate bool Shape(float x, float y);   // document pixels, y up

            static Shape Circle(float cx, float cy, float r) => (x, y) => (x - cx) * (x - cx) + (y - cy) * (y - cy) <= r * r;
            static Shape Ellipse(float cx, float cy, float rx, float ry) => (x, y) => (x - cx) * (x - cx) / (rx * rx) + (y - cy) * (y - cy) / (ry * ry) <= 1f;
            static Shape Box(float x0, float y0, float x1, float y1) => (x, y) => x >= x0 && x <= x1 && y >= y0 && y <= y1;
            static Shape Capsule(float ax, float ay, float bx, float by, float r) => (x, y) =>
                Rig2DLayout.SegmentDistance(new Vector2(x, y), new Vector2(ax, ay), new Vector2(bx, by)) <= r;
            static Shape Or(Shape a, Shape b) => (x, y) => a(x, y) || b(x, y);
            static Shape Minus(Shape a, Shape b) => (x, y) => a(x, y) && !b(x, y);

            /// <summary>The courier. With `face`, a face to animate: an eye white and an iris per
            /// side under lids with an opening (open, half, closed), a half-open mouth and back
            /// hair; `thinLids` draws the closed lids as a line that leaves the iris showing.</summary>
            public static byte[] Courier(int w, int h, bool face = false, bool thinLids = false)
            {
                // bottom to top, as the file stores them
                var hidden = new HashSet<string> { "eyes_closed", "mouth_open", "eyes_half", "mouth_half" };   // saved hidden, as a splitter does
                var layers = new List<(string name, Shape shape, Color32 colour)>
                {
                    ("leg_R", Capsule(86, 140, 82, 32, 12), new Color32(40, 50, 90, 255)),
                    ("foot_R", Ellipse(78, 24, 16, 9), new Color32(30, 30, 30, 255)),
                    ("leg_L", Capsule(114, 140, 118, 32, 12), new Color32(40, 50, 90, 255)),
                    ("foot_L", Ellipse(122, 24, 16, 9), new Color32(30, 30, 30, 255)),
                    ("pelvis", Box(72, 122, 128, 168), new Color32(50, 60, 100, 255)),
                    ("bag", Box(128, 112, 150, 140), new Color32(150, 100, 40, 255)),
                    ("head", Circle(100, 272, 32), new Color32(240, 200, 170, 255)),
                    ("eyes_open", Or(Box(84, 274, 92, 282), Box(108, 274, 116, 282)), new Color32(20, 20, 20, 255)),
                    ("eyes_closed", Or(Box(83, 277, 93, 279), Box(107, 277, 117, 279)), new Color32(20, 20, 20, 255)),
                    ("mouth_closed", Box(93, 255, 107, 258), new Color32(120, 40, 40, 255)),
                    ("mouth_open", Ellipse(100, 256, 6, 5), new Color32(90, 20, 20, 255)),
                    ("torso", Or(Box(70, 150, 130, 240), Circle(100, 236, 12)), new Color32(230, 120, 30, 255)),
                    ("arm_R", Capsule(70, 234, 55, 152, 9), new Color32(230, 120, 30, 255)),
                    ("hand_R", Circle(53, 142, 10), new Color32(240, 200, 170, 255)),
                    ("arm_L", Capsule(130, 234, 145, 152, 9), new Color32(230, 120, 30, 255)),
                    ("hand_L", Circle(147, 142, 10), new Color32(240, 200, 170, 255)),
                    ("hair_front", Ellipse(100, 296, 30, 10), new Color32(60, 40, 30, 255)),
                };
                if (face)
                {
                    // the character's left eye is on screen right
                    Shape lidL = Box(103, 271, 121, 285), lidR = Box(79, 271, 97, 285);
                    Shape Lids(float cy, float ry) => Or(Minus(lidL, Ellipse(112, cy, 6, ry)), Minus(lidR, Ellipse(88, cy, 6, ry)));
                    var skin = new Color32(225, 180, 150, 255);
                    int at = layers.FindIndex(l => l.name == "eyes_open");
                    layers.RemoveAll(l => l.name == "eyes_open" || l.name == "eyes_closed");
                    layers.InsertRange(at, new (string, Shape, Color32)[]
                    {
                        ("eye_white_R", Ellipse(88, 278, 7, 5), new Color32(250, 250, 250, 255)),
                        ("eye_white_L", Ellipse(112, 278, 7, 5), new Color32(250, 250, 250, 255)),
                        ("iris_R", Circle(88, 278, 3), new Color32(40, 90, 160, 255)),
                        ("iris_L", Circle(112, 278, 3), new Color32(40, 90, 160, 255)),
                        ("eyes_open", Lids(278, 4), skin),
                        ("eyes_half", Lids(277, 2), skin),
                        ("eyes_closed", thinLids ? Or(Box(103, 277, 121, 279), Box(79, 277, 97, 279)) : Or(lidL, lidR), skin),
                    });
                    layers.Insert(layers.FindIndex(l => l.name == "mouth_open"), ("mouth_half", Ellipse(100, 256, 6, 3), new Color32(100, 30, 30, 255)));
                    layers.Insert(layers.FindIndex(l => l.name == "head"), ("hair_back", Ellipse(100, 270, 35, 28), new Color32(50, 34, 26, 255)));
                }
                var b = new List<byte>();
                void U16(int v) { b.Add((byte)(v >> 8)); b.Add((byte)v); }
                void U32(long v) { for (int s = 24; s >= 0; s -= 8) b.Add((byte)(v >> s)); }
                void U64(long v) { for (int s = 56; s >= 0; s -= 8) b.Add((byte)(v >> s)); }
                void Ascii(string s) { b.AddRange(Encoding.ASCII.GetBytes(s)); }
                void Patch64(int at, long v) { for (int k = 0; k < 8; k++) b[at + k] = (byte)(v >> (56 - 8 * k)); }
                void Patch32(int at, long v) { for (int k = 0; k < 4; k++) b[at + k] = (byte)(v >> (24 - 8 * k)); }

                Ascii("8BPS"); U16(2); b.AddRange(new byte[6]);
                U16(4); U32(h); U32(w); U16(8); U16(3);      // RGB + transparency, 8 bit
                U32(0); U32(0);                              // colour mode data, image resources
                int lmi = b.Count; U64(0);
                int li = b.Count; U64(0);
                U16(layers.Count);
                // records: crop each layer to its opaque box (image rows, y down)
                var crops = new List<(int top, int left, int bottom, int right, byte[][] planes)>();
                var comp = new Color32[w * h];
                for (int n = 0; n < layers.Count; n++)
                {
                    var (name, shape, colour) = layers[n];
                    int top = h, left = w, bottom = 0, right = 0;
                    for (int y = 0; y < h; y++)
                        for (int x = 0; x < w; x++)
                            if (shape(x + 0.5f, h - y - 0.5f)) { top = Mathf.Min(top, y); left = Mathf.Min(left, x); bottom = Mathf.Max(bottom, y + 1); right = Mathf.Max(right, x + 1); }
                    int cw = right - left, ch = bottom - top;
                    var planes = new byte[4][];
                    for (int c = 0; c < 4; c++) planes[c] = new byte[cw * ch];
                    for (int y = 0; y < ch; y++)
                        for (int x = 0; x < cw; x++)
                        {
                            bool inside = shape(left + x + 0.5f, h - (top + y) - 0.5f);
                            int i = y * cw + x;
                            planes[0][i] = inside ? (byte)255 : (byte)0;     // channel -1: transparency
                            planes[1][i] = colour.r; planes[2][i] = colour.g; planes[3][i] = colour.b;
                            if (inside && !hidden.Contains(name)) comp[(top + y) * w + left + x] = colour;
                        }
                    crops.Add((top, left, bottom, right, planes));
                    U32(top); U32(left); U32(bottom); U32(right);
                    U16(4);
                    foreach (int id in new[] { -1, 0, 1, 2 }) { U16(id & 0xFFFF); U64(2 + cw * ch); }
                    Ascii("8BIMnorm"); b.Add(255); b.Add(0); b.Add((byte)(0x08 | (hidden.Contains(name) ? 0x02 : 0))); b.Add(0);
                    int extraAt = b.Count; U32(0);
                    int start = b.Count;
                    U32(0); U32(0);                                          // no mask, no blending ranges
                    byte[] latin = Encoding.ASCII.GetBytes(name);
                    b.Add((byte)latin.Length); b.AddRange(latin);
                    while ((b.Count - start - 8) % 4 != 0) b.Add(0);        // pascal name padded to 4
                    byte[] uni = Encoding.BigEndianUnicode.GetBytes(name);
                    int luniLen = 4 + uni.Length + (4 - (4 + uni.Length) % 4) % 4;
                    Ascii("8BIMluni"); U32(luniLen); U32(name.Length); b.AddRange(uni);
                    for (int k = 4 + uni.Length; k < luniLen; k++) b.Add(0);
                    Ascii("8BIMlyid"); U32(4); U32(n + 2);
                    Patch32(extraAt, b.Count - start);
                }
                foreach (var cr in crops)
                    foreach (byte[] plane in cr.planes) { U16(0); b.AddRange(plane); }
                while ((b.Count - li - 8) % 4 != 0) b.Add(0);
                Patch64(li, b.Count - li - 8);
                U32(0);                                                      // global layer mask info
                Patch64(lmi, b.Count - lmi - 8);
                U16(0);                                                      // merged image, raw, planar
                for (int c = 0; c < 4; c++)
                    for (int i = 0; i < w * h; i++)
                        b.Add(c == 0 ? comp[i].r : c == 1 ? comp[i].g : c == 2 ? comp[i].b : comp[i].a);
                return b.ToArray();
            }
        }
    }
}
