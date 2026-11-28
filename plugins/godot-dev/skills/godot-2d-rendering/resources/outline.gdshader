// outline.gdshader: a pixel outline round the opaque part of a sprite, for the courier, a parcel
// that can be picked up, a door that is in reach. Put it on the sprite's ShaderMaterial.
// The outline is drawn on transparent texels next to opaque ones, inside the sprite's rectangle:
// leave at least `width` transparent texels round the art (and between frames of a sheet), or
// the outline is cut off at the frame's edge or picks up the neighbouring frame.
shader_type canvas_item;

uniform vec4 outline_color : source_color = vec4(0.08, 0.06, 0.12, 1.0);
// In texels of the sprite's texture, so a pixel-art outline stays one art pixel wide.
uniform float width : hint_range(0.0, 8.0, 1.0) = 1.0;
// Off: only the four sides count, a thinner outline that leaves corners open.
uniform bool diagonals = true;
// A texel is opaque from this alpha up.
uniform float alpha_threshold : hint_range(0.0, 1.0) = 0.5;
// Fades the outline without touching the sprite: tween it to show and hide the highlight.
uniform float strength : hint_range(0.0, 1.0) = 1.0;

const vec2 SIDES[4] = vec2[4](vec2(1.0, 0.0), vec2(-1.0, 0.0), vec2(0.0, 1.0), vec2(0.0, -1.0));
const vec2 CORNERS[4] = vec2[4](vec2(1.0, 1.0), vec2(-1.0, -1.0), vec2(1.0, -1.0), vec2(-1.0, 1.0));

// TEXTURE is sampled inline: a built-in sampler passed to a function of the shader's own made the
// shader compiler print an engine error when the shader loaded.
void fragment() {
	vec2 px = TEXTURE_PIXEL_SIZE * width;
	float near = 0.0;
	for (int i = 0; i < 4; i++) {
		near = max(near, step(alpha_threshold, texture(TEXTURE, UV + SIDES[i] * px).a));
		if (diagonals) {
			near = max(near, step(alpha_threshold, texture(TEXTURE, UV + CORNERS[i] * px).a));
		}
	}
	float inside = step(alpha_threshold, texture(TEXTURE, UV).a);
	float edge = near * (1.0 - inside) * strength * outline_color.a;
	COLOR = mix(COLOR, vec4(outline_color.rgb, 1.0), edge);
}
