// Experimental adapter for upstream RtF. Only game-derived payloads; no benchmark inputs.
package ckks_fv

import (
	"crypto/rand"
	"crypto/sha512"
	"encoding/binary"
	"encoding/json"
	"fmt"
	"github.com/ldsec/lattigo/v2/utils"
	"math"
	"math/big"
	"os"
	"runtime"
	"runtime/debug"
	"strconv"
	"testing"
	"time"
)

func njNonce(seed []byte, lane int, rubato bool) []byte {
	// One reserved padding nonce is shared ONLY by public zero padding.
	if rubato {
		x := make([]byte, 8)
		binary.BigEndian.PutUint64(x, uint64(lane))
		return x
	}
	x := make([]byte, 40)
	copy(x, seed)
	binary.BigEndian.PutUint64(x[32:], uint64(lane))
	h := sha512.Sum512(x)
	return h[:]
}
func njSeconds(t time.Time) float64 { return time.Since(t).Seconds() }
func njResult(r map[string]interface{}) {
	b, e := json.Marshal(r)
	if e != nil {
		panic(e)
	}
	fmt.Printf("NJHE_RESULT %s\n", b)
}
func njSize(x interface{}) (int, bool) {
	if s, ok := x.(interface{ GetDataLen(bool) int }); ok {
		return s.GetDataLen(true), true
	}
	if s, ok := x.(interface{ MarshalBinarySize() int }); ok {
		return s.MarshalBinarySize(), true
	}
	return 0, false
}
func njMark(phase, stage string) {
	var m runtime.MemStats
	runtime.ReadMemStats(&m)
	fmt.Printf("NJHE_STAGE %s %s heap=%d sys=%d\n", phase, stage, m.HeapAlloc, m.Sys)
}
func njRelease() { runtime.GC(); debug.FreeOSMemory() }
func TestNanoJevSmokeIngress(t *testing.T) {
	payload, err := os.ReadFile(os.Getenv("NJHE_PAYLOAD"))
	if err != nil || len(payload) == 0 {
		t.Fatal("missing game payload", err)
	}
	budget, err := strconv.Atoi(os.Getenv("NJHE_BUDGET"))
	if err != nil || budget <= 0 {
		t.Fatal("budget")
	}
	kind := os.Getenv("NJHE_KIND")
	if kind != "hera" && kind != "rubato" {
		t.Fatal("kind")
	}
	isRubato := kind == "rubato"
	njMark("setup", "parameters")
	hp := RtFHeraParams[0]
	if isRubato {
		hp = RtFRubatoParams[0]
	}
	params, err := hp.Params()
	if err != nil {
		t.Fatal(err)
	}
	rounds, keyLen := 5, 16
	cm, sm := HeraModDownParams128[0].CipherModDown, HeraModDownParams128[0].StCModDown
	if isRubato {
		rp := RubatoParams[RUBATO128S]
		rounds, keyLen = rp.NumRound, rp.Blocksize
		params.SetPlainModulus(rp.PlainModulus)
		cm, sm = RubatoModDownParams[RUBATO128S].CipherModDown, RubatoModDownParams[RUBATO128S].StCModDown
	}
	params.SetLogFVSlots(params.LogN())
	p := params.PlainModulus()
	scale := float64(p) / hp.MessageRatio
	if len(payload) > params.Slots() {
		t.Fatal("payload exceeds one real-slot output; no synthetic truncation")
	}
	width := 4
	if p > 1<<32 {
		width = 8
	}
	frameLen := 36 + width*(len(payload)+1)
	r := map[string]interface{}{"kind": kind, "payload_bytes": len(payload), "request_bytes": frameLen, "budget_bytes": budget, "ring_dimension": params.N(), "slots": params.Slots(), "initial_level": params.MaxLevel(), "plaintext_modulus": p, "message_scale": scale, "response_bytes": nil, "embedding_status": "NOT_IMPLEMENTED", "cerium_handoff": "NOT_IMPLEMENTED", "authentication": "NOT_IMPLEMENTED", "security_audit": "NOT_PERFORMED"}
	if frameLen > budget {
		r["status"] = "REJECT_INGRESS_SIZE"
		njResult(r)
		return
	}
	minSlots := 1
	for minSlots < len(payload) {
		minSlots *= 2
	}
	fmt.Printf("NJHE_PARAMS {\"ring\":%d,\"slots\":%d,\"minimum_payload_slots\":%d,\"q_limbs\":%d,\"special_limbs\":%d,\"residual_limbs\":%d,\"key_words\":%d}\n", params.N(), params.Slots(), minSlots, len(params.Qi()), len(hp.KeySwitchModuli), len(hp.ResidualModuli), keyLen)
	start := time.Now()
	njMark("setup", "fv_keypair")
	kg := NewKeyGenerator(params)
	sk, pk := kg.GenKeyPairSparse(hp.H)
	njMark("setup", "fv_encoders")
	fe := NewMFVEncoder(params)
	ce := NewCKKSEncoder(params)
	enc := NewMFVEncryptorFromPk(params, pk)
	njMark("setup", "fv_slot_to_coeff_matrices")
	mats := fe.GenSlotToCoeffMatFV(2)
	rots := kg.GenRotationIndexesForSlotsToCoeffsMat(mats)
	fmt.Printf("NJHE_ROTATIONS fv_requested=%d\n", len(rots))
	njMark("setup", "fv_rotation_keys")
	rk := kg.GenRotationKeysForRotations(rots, true, sk)
	njMark("setup", "relinearization_key")
	rlk := kg.GenRelinearizationKey(sk)
	njMark("setup", "fv_evaluator")
	ev := NewMFVEvaluator(params, EvaluationKey{Rlk: rlk, Rtks: rk}, mats)
	key := make([]uint64, keyLen)
	for i := range key {
		v, e := rand.Int(rand.Reader, new(big.Int).SetUint64(p))
		if e != nil {
			t.Fatal(e)
		}
		key[i] = v.Uint64()
	}
	var h MFVHera
	var ru MFVRubato
	var kct []*Ciphertext
	njMark("setup", "encrypted_symmetric_key")
	if isRubato {
		ru = NewMFVRubato(RUBATO128S, params, fe, enc, ev, cm[0])
		kct = ru.EncKey(key)
	} else {
		h = NewMFVHera(rounds, params, fe, enc, ev, cm[0])
		kct = h.EncKey(key)
	}
	setupFV := njSeconds(start)
	r["setup_seconds"] = setupFV
	total := 0
	known := true
	for _, v := range []interface{}{pk, rk, rlk} {
		n, ok := njSize(v)
		total += n
		known = known && ok
	}
	for _, v := range kct {
		n, ok := njSize(v)
		total += n
		known = known && ok
	}
	if known {
		r["setup_serialized_size_estimate"] = total
	} else {
		r["setup_serialized_size_estimate"] = nil
	}
	// Key-size accounting includes both phase-specific key sets, not peak residency.
	kg = nil
	pk = nil
	njRelease()
	njMark("setup", "requester_encode")
	// Requester: encode only active bytes plus one public padding residue.
	start = time.Now()
	seed := make([]byte, 32)
	if _, err = rand.Read(seed); err != nil {
		t.Fatal(err)
	}
	coeffs := make([]float64, params.N())
	for i, b := range payload {
		coeffs[utils.BitReverse64(uint64(i), uint64(params.LogN()-1))] = (float64(b) - 128) / 256
	}
	plain := ce.EncodeCoeffsRingTNew(coeffs, scale)
	frame := make([]byte, frameLen)
	copy(frame, seed)
	binary.BigEndian.PutUint32(frame[32:], uint32(len(payload)))
	put := func(i int, v uint64) {
		at := 36 + width*i
		if width == 4 {
			binary.BigEndian.PutUint32(frame[at:], uint32(v))
		} else {
			binary.BigEndian.PutUint64(frame[at:], v)
		}
	}
	for i := 0; i <= len(payload); i++ {
		lane := 2 * i
		if i == len(payload) {
			lane = params.N()
		}
		nonce := njNonce(seed, lane, isRubato)
		var ks []uint64
		if isRubato {
			ks = plainRubato(keyLen, rounds, nonce, seed[:8], key, p, RubatoParams[RUBATO128S].Sigma)
		} else {
			ks = plainHera(rounds, nonce, key, p)
		}
		v := ks[0]
		if i < len(payload) {
			j := utils.BitReverse64(uint64(lane), uint64(params.LogN()))
			v = (v + plain.Value()[0].Coeffs[0][j]) % p
		}
		put(i, v)
	}
	r["requester_seconds"] = njSeconds(start)
	if err = os.WriteFile("/out/request.bin", frame, 0600); err != nil {
		t.Fatal(err)
	}
	// Worker receives only frame, public/evaluation state and encrypted key.
	// No secret-key decryption in this stage. It remains a same-process lab.
	njMark("worker", "masked_input")
	start = time.Now()
	wire, err := os.ReadFile("/out/request.bin")
	if err != nil {
		t.Fatal(err)
	}
	n := int(binary.BigEndian.Uint32(wire[32:]))
	if n != len(payload) || len(wire) != 36+width*(n+1) {
		t.Fatal("frame length")
	}
	nonceSeed := wire[:32]
	get := func(i int) uint64 {
		at := 36 + width*i
		if width == 4 {
			return uint64(binary.BigEndian.Uint32(wire[at:]))
		}
		return binary.BigEndian.Uint64(wire[at:])
	}
	nonces := make([][]byte, params.N())
	masked := ce.EncodeCoeffsRingTNew(make([]float64, params.N()), scale)
	for lane := 0; lane < params.N(); lane++ {
		i := n
		nonceLane := params.N()
		if lane%2 == 0 && lane/2 < n {
			i = lane / 2
			nonceLane = lane
		}
		nonces[lane] = njNonce(nonceSeed, nonceLane, isRubato)
		masked.Value()[0].Coeffs[0][utils.BitReverse64(uint64(lane), uint64(params.LogN()))] = get(i)
	}
	njMark("worker", "fv_keystream")
	var streams []*Ciphertext
	if isRubato {
		streams = ru.Crypt(nonces, nonceSeed[:8], kct, cm)
	} else {
		streams = h.Crypt(nonces, kct, cm)
	}
	r["keystream_seconds"] = njSeconds(start)
	njMark("worker", "fv_slots_to_coefficients")
	ks := ev.SlotsToCoeffs(streams[0], sm)
	ev.ModSwitchMany(ks, ks, ks.Level())
	njMark("worker", "fv_subtract_and_ntt")
	pt := NewPlaintextFVLvl(params, 0)
	fe.FVScaleUp(masked, pt)
	ct := NewCiphertextFVLvl(params, 1, 0)
	ct.Value()[0] = pt.Value()[0].CopyNew()
	ev.Sub(ct, ks, ct)
	ev.TransformToNTT(ct, ct)
	ct.SetScale(math.Exp2(math.Round(math.Log2(float64(params.Qi()[0]) / float64(p) * scale))))
	r["pre_halfboot_seconds"] = njSeconds(start)
	workerFV := njSeconds(start)
	// Only the level-zero ciphertext, secret (lab key provisioning), shared Rlk,
	// and parameters cross this boundary. Retire FV allocations before CKKS setup.
	njMark("setup", "release_fv")
	h = nil
	ru = nil
	kct = nil
	streams = nil
	ks = nil
	ev = nil
	enc = nil
	fe = nil
	mats = nil
	rk = nil
	masked = nil
	pt = nil
	plain = nil
	nonces = nil
	coeffs = nil
	njRelease()
	njMark("setup", "ckks_key_generator")
	deferred := time.Now()
	kg = NewKeyGenerator(params)
	hbRots := kg.GenRotationIndexesForHalfBoot(params.LogSlots(), hp)
	fmt.Printf("NJHE_ROTATIONS ckks_requested=%d\n", len(hbRots))
	njMark("setup", "ckks_rotation_keys")
	hbRK := kg.GenRotationKeysForRotations(hbRots, true, sk)
	kg = nil
	njRelease()
	njMark("setup", "ckks_halfbootstrapper")
	hb, err := NewHalfBootstrapper(params, hp, BootstrappingKey{Rlk: rlk, Rtks: hbRK})
	if err != nil {
		t.Fatal(err)
	}
	if n, ok := njSize(hbRK); known && ok {
		r["setup_serialized_size_estimate"] = total + n
	} else {
		r["setup_serialized_size_estimate"] = nil
	}
	r["deferred_setup_seconds"] = njSeconds(deferred)
	r["setup_seconds"] = setupFV + njSeconds(deferred)
	njMark("worker", "ckks_halfbootstrap")
	hbStart := time.Now()
	out, _ := hb.HalfBoot(ct, false)
	if out == nil {
		t.Fatal("half bootstrap returned nil")
	}
	r["halfbootstrap_seconds"] = njSeconds(hbStart)
	r["worker_seconds"] = workerFV + njSeconds(hbStart)
	r["conversion_wall_seconds_including_deferred_setup"] = njSeconds(start)
	r["half_bootstraps"] = 1
	r["output_level"] = out.Level()
	if size, ok := njSize(out); ok {
		r["internal_ciphertext_size_estimate"] = size
	}
	njMark("verify", "requester_decode")
	// Requester-only final verification of ALL payload bytes; not inference response.
	start = time.Now()
	vals := ce.DecodeComplex(NewCKKSDecryptor(params, sk).DecryptNew(out), params.LogSlots())
	recovered := make([]byte, len(payload))
	maxErr := 0.0
	bad := 0
	for i, b := range payload {
		v := real(vals[i])
		e := math.Abs(v - (float64(b)-128)/256)
		if math.IsNaN(e) || math.IsInf(e, 0) {
			t.Fatal("nonfinite output")
		}
		maxErr = math.Max(maxErr, e)
		q := math.Round(v*256 + 128)
		if q < 0 || q > 255 || int(q) != int(b) {
			bad++
		}
		recovered[i] = byte(int(q) & 255)
	}
	r["verify_seconds"] = njSeconds(start)
	r["max_abs_error"] = maxErr
	r["incorrect_bytes"] = bad
	r["status"] = "FAIL_BYTE_RECOVERY"
	if bad == 0 && maxErr < 1.0/512 {
		r["status"] = "PASS_PAYLOAD_RECOVERY_ONLY"
	}
	if err = os.WriteFile("/out/recovered.bin", recovered, 0600); err != nil {
		t.Fatal(err)
	}
	njResult(r)
}
