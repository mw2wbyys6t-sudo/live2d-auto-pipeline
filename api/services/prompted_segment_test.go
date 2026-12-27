package services

import (
	"bytes"
	"encoding/base64"
	"image"
	"image/png"
	"math"
	"testing"
)

func promptPNG() string {
	var buf bytes.Buffer
	png.Encode(&buf, image.NewNRGBA(image.Rect(0, 0, 64, 48)))
	return "data:image/png;base64," + base64.StdEncoding.EncodeToString(buf.Bytes())
}

func TestPromptedSegmentCoordinates(t *testing.T) {
	for _, req := range []PromptedSegmentRequest{
		{Image: promptPNG()},
		{Image: promptPNG(), Points: []SegmentPoint{{X: 64, Y: 1, Label: 1}}},
		{Image: promptPNG(), Points: []SegmentPoint{{X: 1, Y: 1, Label: 2}}},
		{Image: promptPNG(), Points: []SegmentPoint{{X: math.NaN(), Y: 1, Label: 1}}},
		{Image: promptPNG(), Box: []float64{0, 0, 0, 20}},
		{Image: promptPNG(), Box: []float64{0, 0, 65, 20}},
		{Image: promptPNG(), Box: []float64{0, 0, 20}},
	} {
		if err := req.validate(); err == nil {
			t.Fatalf("accepted invalid request %#v", req)
		}
	}
	for _, req := range []PromptedSegmentRequest{
		{Image: promptPNG(), Points: []SegmentPoint{{X: 1, Y: 2, Label: 1}, {X: 20, Y: 20, Label: 0}}},
		{Image: promptPNG(), Box: []float64{0, 0, 64, 48}},
	} {
		if err := req.validate(); err != nil {
			t.Fatal(err)
		}
	}
}
