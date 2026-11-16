// FaceDriver2D.cs — the face of a layered character that AutoRig2D rigged, driven by parameters
// in Live2D Cubism's ranges: head turn, nod and tilt, a body lean, eyelids, gaze and mouth. Key
// the public floats from an Animator or a Timeline, or set them from code; on top of them the
// component adds a look-at (the eyes lead, the head follows), blinks, a small idle motion,
// saccades, lip sync from an AudioSource and blendable expression presets, then smooths every
// parameter with a critically damped spring so nothing snaps.
//
// Copy beside RigDriver2D.cs (same Runtime assembly, same GameObject). It writes no Transform
// and no resolver itself: RigDriver2D is the only writer, and this component goes through its
// AddRot / AddMove / SetEyes / SetMouth. It has no Update of its own either: RigDriver2D.Tick
// calls Step(dt) between the pose and the springs. Tests and captures call Step(dt) or Pose(v).
//
//   parameter      range      drives
//   angleX         -30 .. 30  head turn: every `parallax` bone moves (angleX / 30) * k * maxShift
//                             pixels along x (positive: toward the picture's right)
//   angleY         -30 .. 30  nod: the same along y (positive: up)
//   angleZ         -30 .. 30  tilt: the neck turns (angleZ / 30) * tiltDegrees, counter-clockwise
//   bodyAngleX     -10 .. 10  the chest leans (bodyAngleX / 10) * bodyLeanDegrees toward +x
//   eyeOpen          0 .. 1   eyelids: the eyes' open / half / closed label
//   eyeBallX / Y    -1 .. 1   gaze: every `gaze` bone moves eyeBall * (rx, ry) pixels
//   mouthOpenY       0 .. 1   the mouth's closed / half / open label
//
// headWidth, maxShift, parallax and gaze come from the rig file's `face` block (AutoRig2D fills
// them in the variant). A library with no `half` label runs on two states.
using System;
using UnityEngine;

namespace UnityDev.Rig2D
{
    [DisallowMultipleComponent]
    [RequireComponent(typeof(RigDriver2D))]
    public sealed class FaceDriver2D : MonoBehaviour
    {
        /// <summary>One value per parameter, in the parameter's own range.</summary>
        [Serializable]
        public struct Values
        {
            public float angleX, angleY, angleZ, bodyAngleX, eyeOpen, eyeBallX, eyeBallY, mouthOpenY;

            /// <summary>Looking straight ahead, eyes open, mouth closed.</summary>
            public static Values Rest => new Values { eyeOpen = 1f };

            public Values Clamped() => new Values
            {
                angleX = Mathf.Clamp(angleX, -30f, 30f), angleY = Mathf.Clamp(angleY, -30f, 30f), angleZ = Mathf.Clamp(angleZ, -30f, 30f),
                bodyAngleX = Mathf.Clamp(bodyAngleX, -10f, 10f), eyeOpen = Mathf.Clamp01(eyeOpen),
                eyeBallX = Mathf.Clamp(eyeBallX, -1f, 1f), eyeBallY = Mathf.Clamp(eyeBallY, -1f, 1f), mouthOpenY = Mathf.Clamp01(mouthOpenY)
            };

            public Values Plus(Values o, float w) => new Values
            {
                angleX = angleX + w * o.angleX, angleY = angleY + w * o.angleY, angleZ = angleZ + w * o.angleZ,
                bodyAngleX = bodyAngleX + w * o.bodyAngleX, eyeOpen = eyeOpen + w * o.eyeOpen,
                eyeBallX = eyeBallX + w * o.eyeBallX, eyeBallY = eyeBallY + w * o.eyeBallY, mouthOpenY = mouthOpenY + w * o.mouthOpenY
            };
        }

        /// <summary>A bone that shifts with the head turn, k times maxShift at the limit.</summary>
        [Serializable] public struct Parallax { public string bone; public float k; }
        /// <summary>An iris bone and how far it travels at eyeBall = 1, in pixels.</summary>
        [Serializable] public struct Gaze { public string bone; public float rx, ry; }
        /// <summary>A lid bone and how far it travels (pixels, y down) while the eye closes: the
        /// lash rides it down over the eye, then the closed state swaps in and the bone is home.</summary>
        [Serializable] public struct Lid { public string bone; public float dx, dy; }
        /// <summary>Offsets added to the parameters, times weight.</summary>
        [Serializable]
        public sealed class Expression
        {
            public string name;
            public Values offset;
            [Range(0f, 1f)] public float weight;
        }

        [Header("Parameters (Cubism ranges)")]
        [Range(-30f, 30f)] public float angleX;
        [Range(-30f, 30f)] public float angleY;
        [Range(-30f, 30f)] public float angleZ;
        [Range(-10f, 10f)] public float bodyAngleX;
        [Range(0f, 1f)] public float eyeOpen = 1f;
        [Range(-1f, 1f)] public float eyeBallX;
        [Range(-1f, 1f)] public float eyeBallY;
        [Range(0f, 1f)] public float mouthOpenY;

        [Header("Smoothing (seconds; 0: none)")]
        [Min(0f)] public float headSmooth = 0.16f;
        [Min(0f)] public float bodySmooth = 0.3f;
        [Min(0f)] public float eyeSmooth = 0.05f;
        [Tooltip("The mouth opens over mouthAttack and closes over mouthRelease.")]
        [Min(0f)] public float mouthAttack = 0.03f;
        [Min(0f)] public float mouthRelease = 0.09f;

        [Header("Look-at")]
        [Tooltip("Looked at when set; else the pointer when usePointer is on.")] public Transform lookTarget;
        public bool usePointer;
        [Tooltip("The pointer in screen pixels; the game writes it from whichever input API it uses.")] public Vector2 pointerScreen;
        [Tooltip("Empty: Camera.main.")] public Camera pointerCamera;
        [Tooltip("Distance, in head widths, at which the eyes reach their limit.")] [Min(0.1f)] public float lookRange = 3f;
        [Tooltip("Share of the look the head takes over once it has caught up.")] [Range(0f, 1f)] public float headFollow = 0.6f;
        [Range(0f, 1f)] public float bodyFollow = 0.25f;
        [Tooltip("Seconds the head lags the eyes.")] [Min(0f)] public float headLag = 0.25f;

        [Header("Blink")]
        public bool blink = true;
        [Min(0.3f)] public float blinkInterval = 3f;
        [Tooltip("Seconds: the lids close fast, hold, and open more slowly.")] [Min(0.01f)] public float blinkClose = 0.06f;
        [Min(0f)] public float blinkHold = 0.04f;
        [Min(0.01f)] public float blinkOpen = 0.14f;
        [Tooltip("Chance that a blink is followed by a second one.")] [Range(0f, 1f)] public float doubleBlink = 0.15f;
        [Tooltip("A gaze jump of this size (eyeBall units) blinks; 0: never.")] [Range(0f, 2f)] public float blinkOnGazeShift = 0.7f;

        [Header("Idle")]
        public bool idleMotion = true;
        [Tooltip("Degrees of head sway.")] [Range(0f, 10f)] public float idleAngle = 2f;
        public bool saccades = true;
        [Range(0f, 0.5f)] public float saccadeSize = 0.08f;

        [Header("Lip sync")]
        [Tooltip("The voice; its output level opens the mouth.")] public AudioSource voice;
        [Min(0f)] public float voiceGain = 8f;
        [Tooltip("0..1 from another analyser replaces the AudioSource read; below 0: read the AudioSource.")]
        [Range(-1f, 1f)] public float voiceLevel = -1f;

        [Header("Head (from the rig file's face block)")]
        [Tooltip("Head width in pixels.")] public float headWidth;
        [Tooltip("The largest shift of a k = 1 bone, in pixels.")] public float maxShift;
        public Parallax[] parallax = new Parallax[0];
        public Gaze[] gaze = new Gaze[0];
        public Lid[] lids = new Lid[0];
        [Range(0f, 30f)] public float tiltDegrees = 6f;
        [Range(0f, 10f)] public float bodyLeanDegrees = 3f;
        [Tooltip("Head widths the spring tips (hair) are left behind over a turn from the middle to one end.")]
        [Range(0f, 0.5f)] public float hairSway = 0.04f;

        [Header("Expressions")]
        public Expression[] expressions =
        {
            new Expression { name = "curious", offset = new Values { angleZ = 9f, eyeBallY = 0.2f } },
            new Expression { name = "sleepy", offset = new Values { eyeOpen = -0.45f, angleY = -6f } },
            new Expression { name = "surprised", offset = new Values { angleY = 4f, mouthOpenY = 0.5f } },
            new Expression { name = "shy", offset = new Values { angleX = -8f, angleY = -5f, eyeBallX = 0.5f, eyeBallY = -0.3f } },
        };
        [Tooltip("Seconds an expression takes to blend in or out.")] [Min(0f)] public float expressionFade = 0.25f;

        [Tooltip("Seeds the blink and saccade timing, so a run repeats.")] public int seed = 1;

        // eyelid and mouth levels: closed below Lo, open above Hi, half between; one line when
        // the library has no half label. Band is the hysteresis either side of a line.
        const float EyeLo = 0.25f, EyeHi = 0.75f, EyeTwo = 0.5f, EyeBand = 0.05f, EyeTwoBand = 0.1f;
        const float MouthLo = 0.2f, MouthHi = 0.6f, MouthTwo = 0.35f, MouthBand = 0.05f;
        static readonly int[] TalkPattern = { 1, 0, 1, 1, 0, 1, 0, 0, 1, 0, 1, 1, 1, 0, 0, 0 };

        RigDriver2D _drv;
        float _ppu = 100f, _clock;
        bool _eyesHalf, _mouthHalf;
        Values _cur = Values.Rest, _vel;
        Vector2 _headLook, _headLookVel, _gazeAnchor, _saccade;
        float[] _exprW = new float[0], _exprVel = new float[0];
        float _blinkAt = -1f, _untilBlink, _sinceBlink = 10f, _untilSaccade;
        bool _secondBlink, _blinkAsked;
        int _eyeState = 2, _mouthState;
        uint _rng;
        readonly float[] _samples = new float[256];

        /// <summary>The smoothed values in use this frame.</summary>
        public Values Current => _cur;
        /// <summary>0 closed, 1 half, 2 open.</summary>
        public int EyeState => _eyeState;
        public int MouthState => _mouthState;
        /// <summary>True when the eyes' (the mouth's) library has the half label.</summary>
        public bool EyesHaveHalf => _eyesHalf;
        public bool HasLids => lids != null && lids.Length > 0;
        /// <summary>0..1: how far down the lid bones are. 0 open and once the closed state shows.</summary>
        public float LidDown => HasLids && _eyeState != 0 ? Mathf.Clamp01((1f - _cur.eyeOpen) / (1f - EyeTwo)) : 0f;
        public bool MouthHasHalf => _mouthHalf;
        public bool Blinking => _blinkAt >= 0f;

        void OnEnable() { Bind(); }

        void OnDisable() { if (_drv) _drv.ClearOffsets(); }

        /// <summary>Finds the RigDriver2D beside it, reads which labels the library has and
        /// restarts the timers from `seed`. Call again after the library or the hierarchy changes.</summary>
        public void Bind()
        {
            _drv = GetComponent<RigDriver2D>();
            if (_drv == null) return;
            foreach (SpriteRenderer r in GetComponentsInChildren<SpriteRenderer>(true))
                if (r.sprite != null) { _ppu = Mathf.Max(r.sprite.pixelsPerUnit, 1e-3f); break; }
            _eyesHalf = !HasLids && _drv.HasEyes(_drv.halfLabel);       // with lid bones the half state is the lid's
            _mouthHalf = _drv.HasMouth(_drv.halfLabel);
            Restart();
        }

        /// <summary>Back to the parameters as they are set now, with the timers restarted.</summary>
        public void Restart()
        {
            _rng = (uint)seed * 2654435761u + 1u;
            _clock = 0f;
            _cur = Fields().Clamped();
            _vel = default;
            _headLook = _headLookVel = _saccade = Vector2.zero;
            _gazeAnchor = new Vector2(eyeBallX, eyeBallY);
            _blinkAt = -1f; _secondBlink = _blinkAsked = false; _sinceBlink = 10f;
            _untilBlink = blinkInterval * Mathf.Lerp(0.6f, 1.4f, Rand());
            _untilSaccade = Mathf.Lerp(0.6f, 2.2f, Rand());
            _eyeState = Fresh(_cur.eyeOpen, _eyesHalf, EyeLo, EyeHi, EyeTwo);
            _mouthState = Fresh(_cur.mouthOpenY, _mouthHalf, MouthLo, MouthHi, MouthTwo);
        }

        Values Fields() => new Values
        {
            angleX = angleX, angleY = angleY, angleZ = angleZ, bodyAngleX = bodyAngleX,
            eyeOpen = eyeOpen, eyeBallX = eyeBallX, eyeBallY = eyeBallY, mouthOpenY = mouthOpenY
        };

        float Rand()
        {
            _rng ^= _rng << 13; _rng ^= _rng >> 17; _rng ^= _rng << 5;
            return (_rng & 0xFFFFFF) / 16777216f;
        }

        /// <summary>Blinks now (once the current blink, if any, is over).</summary>
        public void Blink() { _blinkAsked = true; }

        /// <summary>Sets the weight an expression blends to; `only` fades every other one out.
        /// Returns false when no expression has that name.</summary>
        public bool SetExpression(string name, float weight = 1f, bool only = true)
        {
            bool found = false;
            foreach (Expression e in expressions)
            {
                if (e == null) continue;
                if (e.name == name) { e.weight = Mathf.Clamp01(weight); found = true; }
                else if (only) e.weight = 0f;
            }
            return found;
        }

        /// <summary>Looks at a screen point (pixels) through a camera: sets usePointer.</summary>
        public void LookAtPointer(Vector2 screen, Camera cam = null)
        {
            usePointer = true; pointerScreen = screen;
            if (cam) pointerCamera = cam;
        }

        // ------------------------------------------------------------------ one frame

        /// <summary>Advances every source by dt, smooths the parameters and hands the result to
        /// RigDriver2D (offsets on the current pose, the eye and mouth labels). RigDriver2D.Tick
        /// calls it after the pose and before the springs.</summary>
        public void Step(float dt)
        {
            if (_drv == null) { Bind(); if (_drv == null) return; }
            dt = Mathf.Clamp(dt, 0f, 0.1f);
            _clock += dt;
            Values t = Fields();

            // expressions: offsets, each fading to its weight
            if (_exprW.Length != expressions.Length) { _exprW = new float[expressions.Length]; _exprVel = new float[expressions.Length]; }
            for (int i = 0; i < expressions.Length; i++)
            {
                Expression e = expressions[i];
                if (e == null) continue;
                _exprW[i] = Damp(_exprW[i], Mathf.Clamp01(e.weight), ref _exprVel[i], expressionFade, dt);
                if (_exprW[i] > 1e-4f) t = t.Plus(e.offset, _exprW[i]);
            }

            // look-at: the eyes take the whole look at once; the head follows after headLag and
            // the eyes give that share back as it arrives
            bool looking = LookDirection(out Vector2 look);
            _headLook.x = Damp(_headLook.x, look.x, ref _headLookVel.x, headLag, dt);
            _headLook.y = Damp(_headLook.y, look.y, ref _headLookVel.y, headLag, dt);
            if (looking)
            {
                t.eyeBallX += look.x - headFollow * _headLook.x;
                t.eyeBallY += look.y - headFollow * _headLook.y;
            }
            t.angleX += 30f * headFollow * _headLook.x;
            t.angleY += 30f * headFollow * _headLook.y;
            t.bodyAngleX += 10f * bodyFollow * _headLook.x;

            // a large gaze shift blinks; a slow pursuit does not
            Vector2 gazeNow = new Vector2(eyeBallX, eyeBallY) + look;
            bool shift = blinkOnGazeShift > 0f && (gazeNow - _gazeAnchor).magnitude > blinkOnGazeShift;
            _gazeAnchor = shift ? gazeNow : Vector2.MoveTowards(_gazeAnchor, gazeNow, 0.75f * dt);

            if (idleMotion)
            {
                const float tau = Mathf.PI * 2f;
                t.angleX += idleAngle * (0.6f * Mathf.Sin(tau * _clock / 5.3f) + 0.4f * Mathf.Sin(tau * _clock / 3.1f + 1.3f));
                t.angleY += idleAngle * 0.5f * Mathf.Sin(tau * _clock / 4.1f + 0.7f);
                t.angleZ += idleAngle * 0.6f * Mathf.Sin(tau * _clock / 6.7f + 2.1f);
            }
            if (saccades)
            {
                _untilSaccade -= dt;
                if (_untilSaccade <= 0f)
                {
                    _saccade = new Vector2(Rand() * 2f - 1f, Rand() - 0.5f) * saccadeSize;
                    _untilSaccade = Mathf.Lerp(0.6f, 2.2f, Rand());
                }
                t.eyeBallX += _saccade.x; t.eyeBallY += _saccade.y;
            }
            else _saccade = Vector2.zero;

            t = t.Clamped();
            Vector2 turned = new Vector2(_cur.angleX, _cur.angleY);
            _cur.angleX = Damp(_cur.angleX, t.angleX, ref _vel.angleX, headSmooth, dt);
            _cur.angleY = Damp(_cur.angleY, t.angleY, ref _vel.angleY, headSmooth, dt);
            _cur.angleZ = Damp(_cur.angleZ, t.angleZ, ref _vel.angleZ, headSmooth, dt);
            // the hair is left behind by the turn, then swings back on its spring
            turned = (new Vector2(_cur.angleX, _cur.angleY) - turned) / 30f;
            if (hairSway > 0f && headWidth > 0f && turned != Vector2.zero) _drv.PushSprings(-turned * hairSway * headWidth / _ppu);
            _cur.bodyAngleX = Damp(_cur.bodyAngleX, t.bodyAngleX, ref _vel.bodyAngleX, bodySmooth, dt);
            _cur.eyeBallX = Damp(_cur.eyeBallX, t.eyeBallX, ref _vel.eyeBallX, eyeSmooth, dt);
            _cur.eyeBallY = Damp(_cur.eyeBallY, t.eyeBallY, ref _vel.eyeBallY, eyeSmooth, dt);

            // eyelids: the parameter times the blink's own curve (a keyed curve is not smoothed again)
            _cur.eyeOpen = t.eyeOpen * BlinkLid(dt, shift);

            // mouth: the parameter, the voice, or the talk pattern, whichever is widest
            float mouth = Mathf.Max(t.mouthOpenY, Voice());
            if (_drv.motion == RigDriver2D.Motion.Talk && mouth <= 0f)
                mouth = 0.85f * TalkPattern[Mathf.FloorToInt(_clock * 8f) % TalkPattern.Length];
            _cur.mouthOpenY = Damp(_cur.mouthOpenY, mouth, ref _vel.mouthOpenY, mouth > _cur.mouthOpenY ? mouthAttack : mouthRelease, dt);

            _eyeState = Level(_cur.eyeOpen, _eyeState, _eyesHalf, EyeLo, EyeHi, EyeBand, EyeTwo, EyeTwoBand);
            _mouthState = Level(_cur.mouthOpenY, _mouthState, _mouthHalf, MouthLo, MouthHi, MouthBand, MouthTwo, MouthBand);
            Apply();
        }

        /// <summary>Jumps to v with no smoothing and no automatic source, and applies it: a pose
        /// for a gate or a capture.</summary>
        public void Pose(Values v)
        {
            if (_drv == null) { Bind(); if (_drv == null) return; }
            _cur = v.Clamped();
            _vel = default;
            _eyeState = Fresh(_cur.eyeOpen, _eyesHalf, EyeLo, EyeHi, EyeTwo);
            _mouthState = Fresh(_cur.mouthOpenY, _mouthHalf, MouthLo, MouthHi, MouthTwo);
            Apply();
        }

        void Apply()
        {
            Vector2 turn = new Vector2(_cur.angleX, _cur.angleY) / 30f * (maxShift / _ppu);
            if (parallax != null)
                foreach (Parallax p in parallax) _drv.AddMove(p.bone, turn * p.k);
            if (gaze != null)
                foreach (Gaze g in gaze) _drv.AddMove(g.bone, new Vector2(_cur.eyeBallX * g.rx, _cur.eyeBallY * g.ry) / _ppu);
            if (HasLids)
            {
                float down = LidDown;
                foreach (Lid l in lids) _drv.AddMove(l.bone, new Vector2(l.dx, -l.dy) * down / _ppu);
            }
            _drv.AddRot("neck", _cur.angleZ / 30f * tiltDegrees);
            _drv.AddRot("chest", -_cur.bodyAngleX / 10f * bodyLeanDegrees);
            _drv.SetEyes(_eyeState == 0 ? _drv.closedLabel : _eyeState == 1 ? _drv.halfLabel : _drv.openLabel);
            _drv.SetMouth(_mouthState == 0 ? _drv.closedLabel : _mouthState == 1 ? _drv.halfLabel : _drv.openLabel);
            _drv.ApplyOffsets();
        }

        // ------------------------------------------------------------------ sources

        // -1..1 per axis toward the target, along the root's axes; false with no target
        bool LookDirection(out Vector2 look)
        {
            look = Vector2.zero;
            Transform head = _drv.Bone("face") ?? _drv.Bone("neck") ?? transform;
            Vector3 world;
            if (lookTarget) world = lookTarget.position;
            else if (usePointer)
            {
                Camera cam = pointerCamera ? pointerCamera : Camera.main;
                if (!cam) return false;
                float depth = Vector3.Dot(head.position - cam.transform.position, cam.transform.forward);
                world = cam.ScreenToWorldPoint(new Vector3(pointerScreen.x, pointerScreen.y, depth));
            }
            else return false;
            Vector3 d = transform.InverseTransformVector(world - head.position);
            float range = lookRange * (headWidth > 0f ? headWidth / _ppu : 0.15f * _drv.Height);
            look = new Vector2(Mathf.Clamp(d.x / range, -1f, 1f), Mathf.Clamp(d.y / range, -1f, 1f));
            return true;
        }

        // 1 open .. 0 closed: a fast close, a hold, a slower open; now and then a second blink
        float BlinkLid(float dt, bool gazeShift)
        {
            if (_blinkAt < 0f)
            {
                _sinceBlink += dt;
                _untilBlink -= dt;
                bool due = blink && (_untilBlink <= 0f || (gazeShift && _sinceBlink > 0.4f));
                if (!due && !_blinkAsked) return 1f;
                _blinkAsked = false;
                _blinkAt = 0f;
            }
            else _blinkAt += dt;
            float u = _blinkAt;
            if (u < blinkClose) return 1f - u / blinkClose;
            u -= blinkClose;
            if (u < blinkHold) return 0f;
            u -= blinkHold;
            if (u < blinkOpen) return u / blinkOpen;
            _blinkAt = -1f; _sinceBlink = 0f;
            if (!_secondBlink && Rand() < doubleBlink) { _secondBlink = true; _untilBlink = Mathf.Lerp(0.08f, 0.16f, Rand()); }
            else { _secondBlink = false; _untilBlink = blinkInterval * Mathf.Lerp(0.6f, 1.4f, Rand()); }
            return 1f;
        }

        float Voice()
        {
            if (voiceLevel >= 0f) return Mathf.Clamp01(voiceLevel);
            if (voice == null || !voice.isPlaying) return 0f;
            voice.GetOutputData(_samples, 0);
            float sum = 0f;
            foreach (float s in _samples) sum += s * s;
            return Mathf.Clamp01(Mathf.Sqrt(sum / _samples.Length) * voiceGain);
        }

        // ------------------------------------------------------------------ helpers

        /// <summary>A critically damped step from x toward target over about `time` seconds. It
        /// never passes the target.</summary>
        public static float Damp(float x, float target, ref float velocity, float time, float dt)
        {
            if (time <= 1e-4f || dt <= 0f) { if (time <= 1e-4f) { velocity = 0f; return target; } return x; }
            float omega = 2f / time, e = omega * dt;
            float decay = 1f / (1f + e + 0.48f * e * e + 0.235f * e * e * e);
            float change = x - target, temp = (velocity + omega * change) * dt;
            velocity = (velocity - omega * temp) * decay;
            float o = target + (change + temp) * decay;
            if ((target - x > 0f) == (o > target)) { o = target; velocity = 0f; }
            return o;
        }

        /// <summary>The level (0, 1, 2) of v given the level it was at: a line is crossed only by
        /// more than its band. With `three` false there are two levels, 0 and 2.</summary>
        public static int Level(float v, int state, bool three, float lo, float hi, float band, float two, float twoBand)
        {
            if (!three) return state == 0 ? (v > two + twoBand ? 2 : 0) : (v < two - twoBand ? 0 : 2);
            switch (state)
            {
                case 0: return v > hi + band ? 2 : v > lo + band ? 1 : 0;
                case 1: return v < lo - band ? 0 : v > hi + band ? 2 : 1;
                default: return v < lo - band ? 0 : v < hi - band ? 1 : 2;
            }
        }

        static int Fresh(float v, bool three, float lo, float hi, float two) =>
            three ? (v < lo ? 0 : v < hi ? 1 : 2) : (v < two ? 0 : 2);
    }
}
