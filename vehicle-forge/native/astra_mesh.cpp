// Astra XO Modkit - native mesh helpers. GPL-3.0-only.
//
// A thin C interface over two permissively licensed libraries:
//   meshoptimizer (c) Arseny Kapoulkine, MIT  -> LOD simplification and glTF stream decoding
//   ufbx (c) Samuli Raivio, MIT               -> FBX and OBJ reading
//
// Nothing here knows about the game. Indices returned by am_simplify always point at
// the caller's original vertices, so the engine keeps its own vertex data untouched.
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

#include <string>
#include <unordered_map>
#include <vector>

#include "vendor/meshoptimizer/meshoptimizer.h"
#include "vendor/ufbx/ufbx.h"

#define AM_API extern "C" __declspec(dllexport)

AM_API int am_version() { return 1; }

// ---------------------------------------------------------------- simplification

// Returns the number of indices written to `out` (never more than `count`).
// attrs: per-vertex float attributes (normal + uv), weighted by `weights`.
// lock:  optional, 1 = keep this vertex, 2 = protect it, 0 = free.
AM_API size_t am_simplify(uint32_t* out, const uint32_t* indices, size_t count, const float* positions,
                          size_t vertices, const float* attrs, size_t attr_count, const float* weights,
                          const uint8_t* lock, size_t target, float max_error, uint32_t options, float* error) {
    float reached = 0.f;
    size_t n;
    if (attr_count)
        n = meshopt_simplifyWithAttributes(out, indices, count, positions, vertices, 12, attrs, attr_count * 4,
                                           weights, attr_count, lock, target, max_error, options, &reached);
    else
        n = meshopt_simplify(out, indices, count, positions, vertices, 12, target, max_error, options, &reached);
    if (error) *error = reached;
    return n;
}

// Connectivity-free fallback for "triangle soup" models that edge collapse cannot reduce.
AM_API size_t am_simplify_sloppy(uint32_t* out, const uint32_t* indices, size_t count, const float* positions,
                                 size_t vertices, size_t target, float max_error, float* error) {
    float reached = 0.f;
    size_t n = meshopt_simplifySloppy(out, indices, count, positions, vertices, 12, nullptr, target, max_error, &reached);
    if (error) *error = reached;
    return n;
}

AM_API float am_scale(const float* positions, size_t vertices) {
    return meshopt_simplifyScale(positions, vertices, 12);
}

// mode: 0 attributes, 1 triangles, 2 indices. filter: 0 none, 1 octahedral, 2 quaternion, 3 exponential.
AM_API int am_decode(int mode, int filter, void* out, size_t count, size_t stride, const uint8_t* src, size_t size) {
    int rc = mode == 0   ? meshopt_decodeVertexBuffer(out, count, stride, src, size)
             : mode == 1 ? meshopt_decodeIndexBuffer(out, count, stride, src, size)
                         : meshopt_decodeIndexSequence(out, count, stride, src, size);
    if (rc) return rc;
    if (filter == 1) meshopt_decodeFilterOct(out, count, stride);
    if (filter == 2) meshopt_decodeFilterQuat(out, count, stride);
    if (filter == 3) meshopt_decodeFilterExp(out, count, stride);
    return 0;
}

// ---------------------------------------------------------------- FBX / OBJ -> GLB

namespace {

struct Vertex {
    float p[3], n[3], uv[2];
};

struct Out {
    std::string bin, views, accessors, meshes, nodes, materials, textures, images, missing;
    int nviews = 0, naccessors = 0, nmeshes = 0, nnodes = 0, nmaterials = 0, ntextures = 0;
};

void sep(std::string& s) {
    if (!s.empty()) s += ',';
}

std::string num(double v) {
    if (!isfinite(v)) v = 0;
    char b[40];
    snprintf(b, sizeof b, "%.9g", v);
    return b;
}

std::string quote(const char* s, size_t n) {
    std::string r = "\"";
    for (size_t i = 0; i < n; i++) {
        unsigned char c = (unsigned char)s[i];
        if (c == '"' || c == '\\') {
            r += '\\';
            r += (char)c;
        } else if (c < 32) {
            char b[8];
            snprintf(b, sizeof b, "\\u%04x", c);
            r += b;
        } else
            r += (char)c;
    }
    return r + "\"";
}

std::string quote(ufbx_string s) { return quote(s.data, s.length); }

int view(Out& o, const void* data, size_t size) {
    while (o.bin.size() & 3) o.bin += '\0';
    sep(o.views);
    o.views += "{\"buffer\":0,\"byteOffset\":" + std::to_string(o.bin.size()) + ",\"byteLength\":" + std::to_string(size) + "}";
    o.bin.append((const char*)data, size);
    return o.nviews++;
}

int accessor(Out& o, int v, int component, size_t count, const char* type, const std::string& extra) {
    sep(o.accessors);
    o.accessors += "{\"bufferView\":" + std::to_string(v) + ",\"componentType\":" + std::to_string(component) +
                   ",\"count\":" + std::to_string(count) + ",\"type\":\"" + type + "\"" + extra + "}";
    return o.naccessors++;
}

double linear(double c) {
    c = c < 0 ? 0 : c > 1 ? 1 : c;
    return c <= 0.04045 ? c / 12.92 : pow((c + 0.055) / 1.055, 2.4);
}

struct Converter {
    ufbx_scene* scene;
    Out o;
    std::unordered_map<const ufbx_texture*, int> textures;
    std::unordered_map<const ufbx_material*, int> materials;
    std::unordered_map<std::string, int> meshes;

    // An image is written as raw bytes; the importer converts whatever format it is to PNG or JPEG.
    int texture(const ufbx_texture* t) {
        if (!t) return -1;
        if (t->type != UFBX_TEXTURE_FILE) {  // layered and shader textures: use the first file they contain
            t = t->file_textures.count ? t->file_textures.data[0] : nullptr;
            if (!t) return -1;
        }
        auto it = textures.find(t);
        if (it != textures.end()) return it->second;
        ufbx_blob content = t->content;
        if (!content.size && t->video) content = t->video->content;
        sep(o.images);
        o.images += "{\"name\":" + quote(t->name.length ? t->name : t->filename);
        if (content.size) {
            int v = view(o, content.data, content.size);
            o.images += ",\"bufferView\":" + std::to_string(v) + ",\"mimeType\":\"application/octet-stream\"";
        }
        o.images += ",\"extras\":{\"files\":[" + quote(t->filename) + "," + quote(t->relative_filename) + "," +
                    quote(t->absolute_filename) + "]}}";
        sep(o.textures);
        o.textures += "{\"source\":" + std::to_string(o.ntextures) + "}";
        return textures[t] = o.ntextures++;
    }

    static const ufbx_texture* map_texture(const ufbx_material_map& m) { return m.texture_enabled || m.texture ? m.texture : nullptr; }

    int material(const ufbx_material* m) {
        if (!m) return -1;
        auto it = materials.find(m);
        if (it != materials.end()) return it->second;
        const ufbx_material_pbr_maps& p = m->pbr;
        const ufbx_material_fbx_maps& f = m->fbx;
        double base[3] = {.8, .8, .8};
        if (p.base_color.has_value) {
            double k = p.base_factor.has_value ? p.base_factor.value_real : 1.0;
            base[0] = p.base_color.value_vec3.x * k;
            base[1] = p.base_color.value_vec3.y * k;
            base[2] = p.base_color.value_vec3.z * k;
        }
        int color = texture(map_texture(p.base_color));
        if (color < 0) color = texture(map_texture(f.diffuse_color));
        // Exporters often leave a black or grey tint behind a texture that is meant to be used as it is.
        if (color >= 0) base[0] = base[1] = base[2] = 1.0;
        double opacity = p.opacity.has_value ? p.opacity.value_real : 1.0;
        if (f.transparency_factor.has_value && f.transparency_factor.value_real > 0 && !p.opacity.has_value) {
            double tint = f.transparency_color.has_value ? f.transparency_color.value_vec3.x : 1.0;
            opacity = 1.0 - f.transparency_factor.value_real * tint;
        }
        if (opacity < 0.02) opacity = 1.0;  // several tools write 0 for "not transparent"
        double rough = p.roughness.has_value ? p.roughness.value_real : .5;
        double metal = p.metalness.has_value ? p.metalness.value_real : 0.0;
        double ek = p.emission_factor.has_value ? p.emission_factor.value_real : 1.0;
        double e[3] = {0, 0, 0};
        if (p.emission_color.has_value) {
            e[0] = p.emission_color.value_vec3.x * ek;
            e[1] = p.emission_color.value_vec3.y * ek;
            e[2] = p.emission_color.value_vec3.z * ek;
        }
        int glow = texture(map_texture(p.emission_color));
        if (glow >= 0) e[0] = e[1] = e[2] = 1.0;
        sep(o.materials);
        o.materials += "{\"name\":" + quote(m->name) + ",\"pbrMetallicRoughness\":{\"baseColorFactor\":[" + num(linear(base[0])) +
                       "," + num(linear(base[1])) + "," + num(linear(base[2])) + "," + num(opacity) + "],\"metallicFactor\":" +
                       num(metal < 0 ? 0 : metal > 1 ? 1 : metal) + ",\"roughnessFactor\":" + num(rough < .04 ? .04 : rough > 1 ? 1 : rough);
        if (color >= 0) o.materials += ",\"baseColorTexture\":{\"index\":" + std::to_string(color) + "}";
        o.materials += "}";
        if (e[0] + e[1] + e[2] > 0.001)
            o.materials += ",\"emissiveFactor\":[" + num(linear(e[0])) + "," + num(linear(e[1])) + "," + num(linear(e[2])) + "]";
        if (glow >= 0) o.materials += ",\"emissiveTexture\":{\"index\":" + std::to_string(glow) + "}";
        if (opacity < .99) o.materials += ",\"alphaMode\":\"BLEND\"";
        if (m->features.double_sided.enabled) o.materials += ",\"doubleSided\":true";
        o.materials += "}";
        return materials[m] = o.nmaterials++;
    }

    int mesh(const ufbx_node* node, const ufbx_mesh* m) {
        // The same mesh with the same materials is written once and shared by its nodes.
        std::string key = std::to_string(m->element_id);
        const ufbx_material_list& list = node->materials.count ? node->materials : m->materials;
        for (size_t i = 0; i < list.count; i++) key += "/" + std::to_string(list.data[i] ? (int)list.data[i]->element_id : -1);
        auto it = meshes.find(key);
        if (it != meshes.end()) return it->second;

        std::string prims;
        std::vector<uint32_t> tri(m->max_face_triangles * 3);
        for (size_t pi = 0; pi < m->material_parts.count; pi++) {
            const ufbx_mesh_part& part = m->material_parts.data[pi];
            if (!part.num_triangles) continue;
            std::vector<Vertex> v;
            v.reserve(part.num_triangles * 3);
            for (size_t fi = 0; fi < part.num_faces; fi++) {
                ufbx_face face = m->faces.data[part.face_indices.data[fi]];
                uint32_t n = ufbx_triangulate_face(tri.data(), tri.size(), m, face);
                for (uint32_t k = 0; k < n * 3; k++) {
                    uint32_t ix = tri[k];
                    ufbx_vec3 p = ufbx_get_vertex_vec3(&m->vertex_position, ix);
                    ufbx_vec3 nn = m->vertex_normal.exists ? ufbx_get_vertex_vec3(&m->vertex_normal, ix) : ufbx_vec3{0, 1, 0};
                    ufbx_vec2 t = m->vertex_uv.exists ? ufbx_get_vertex_vec2(&m->vertex_uv, ix) : ufbx_vec2{0, 0};
                    double l = sqrt(nn.x * nn.x + nn.y * nn.y + nn.z * nn.z);
                    if (!(l > 1e-9)) nn = {0, 1, 0}, l = 1;
                    v.push_back({{(float)p.x, (float)p.y, (float)p.z},
                                 {(float)(nn.x / l), (float)(nn.y / l), (float)(nn.z / l)},
                                 {(float)t.x, (float)(1.0 - t.y)}});
                }
            }
            if (v.empty()) continue;
            std::vector<uint32_t> ix(v.size());
            ufbx_vertex_stream stream = {v.data(), v.size(), sizeof(Vertex)};
            ufbx_error err;
            size_t nv = ufbx_generate_indices(&stream, 1, ix.data(), ix.size(), nullptr, &err);
            if (!nv) continue;
            v.resize(nv);
            float lo[3] = {1e30f, 1e30f, 1e30f}, hi[3] = {-1e30f, -1e30f, -1e30f};
            std::vector<float> pos, nor, uv;
            pos.reserve(nv * 3), nor.reserve(nv * 3), uv.reserve(nv * 2);
            for (const Vertex& a : v) {
                for (int c = 0; c < 3; c++) {
                    pos.push_back(a.p[c]), nor.push_back(a.n[c]);
                    if (a.p[c] < lo[c]) lo[c] = a.p[c];
                    if (a.p[c] > hi[c]) hi[c] = a.p[c];
                }
                uv.push_back(a.uv[0]), uv.push_back(a.uv[1]);
            }
            std::string box = ",\"min\":[" + num(lo[0]) + "," + num(lo[1]) + "," + num(lo[2]) + "],\"max\":[" + num(hi[0]) + "," +
                              num(hi[1]) + "," + num(hi[2]) + "]";
            int ap = accessor(o, view(o, pos.data(), pos.size() * 4), 5126, nv, "VEC3", box);
            int an = accessor(o, view(o, nor.data(), nor.size() * 4), 5126, nv, "VEC3", "");
            int au = m->vertex_uv.exists ? accessor(o, view(o, uv.data(), uv.size() * 4), 5126, nv, "VEC2", "") : -1;
            int ai = accessor(o, view(o, ix.data(), ix.size() * 4), 5125, ix.size(), "SCALAR", "");
            const ufbx_material* mat = pi < list.count ? list.data[pi] : nullptr;
            int mi = material(mat);
            sep(prims);
            prims += "{\"attributes\":{\"POSITION\":" + std::to_string(ap) + ",\"NORMAL\":" + std::to_string(an);
            if (au >= 0) prims += ",\"TEXCOORD_0\":" + std::to_string(au);
            prims += "},\"indices\":" + std::to_string(ai);
            if (mi >= 0) prims += ",\"material\":" + std::to_string(mi);
            prims += "}";
        }
        if (prims.empty()) return meshes[key] = -1;
        sep(o.meshes);
        ufbx_string name = m->name.length ? m->name : node->name;
        o.meshes += "{\"name\":" + quote(name) + ",\"primitives\":[" + prims + "]}";
        return meshes[key] = o.nmeshes++;
    }

    void run() {
        // Node ids match ufbx order, so children can be written before they are visited.
        for (size_t i = 0; i < scene->nodes.count; i++) {
            const ufbx_node* n = scene->nodes.data[i];
            const ufbx_matrix& a = n->node_to_parent;
            std::string s = "{\"name\":" + quote(n->name.length ? n->name.data : "node", n->name.length ? n->name.length : 4);
            s += ",\"matrix\":[";
            for (int c = 0; c < 4; c++) {
                s += num(a.cols[c].x) + "," + num(a.cols[c].y) + "," + num(a.cols[c].z) + (c == 3 ? ",1" : ",0,");
            }
            s += "]";
            if (n->children.count) {
                s += ",\"children\":[";
                for (size_t c = 0; c < n->children.count; c++) s += (c ? "," : "") + std::to_string(n->children.data[c]->typed_id);
                s += "]";
            }
            if (n->mesh && n->visible) {
                int m = mesh(n, n->mesh);
                if (m >= 0) s += ",\"mesh\":" + std::to_string(m);
            }
            sep(o.nodes);
            o.nodes += s + "}";
        }
    }
};

bool write_glb(const char* path, const Out& o, std::string& why) {
    std::string json = "{\"asset\":{\"version\":\"2.0\",\"generator\":\"Astra XO Modkit\"},\"scene\":0,\"scenes\":[{\"nodes\":[0]}],\"nodes\":[" +
                       o.nodes + "],\"meshes\":[" + o.meshes + "],\"accessors\":[" + o.accessors + "],\"bufferViews\":[" + o.views +
                       "],\"materials\":[" + o.materials + "]";
    if (o.ntextures) json += ",\"textures\":[" + o.textures + "],\"images\":[" + o.images + "]";
    std::string bin = o.bin;
    while (bin.size() & 3) bin += '\0';
    json += ",\"buffers\":[{\"byteLength\":" + std::to_string(bin.size()) + "}]}";
    while (json.size() & 3) json += ' ';
    if (bin.size() + json.size() > 0x7fffffffu) {
        why = "This model is larger than 2 GB.";
        return false;
    }
#ifdef _WIN32
    FILE* f = nullptr;
    std::vector<wchar_t> wide;
    {   // UTF-8 path to UTF-16
        const unsigned char* s = (const unsigned char*)path;
        while (*s) {
            uint32_t c = *s++;
            int more = c >= 0xf0 ? 3 : c >= 0xe0 ? 2 : c >= 0xc0 ? 1 : 0;
            if (more) c &= (0x3f >> more);
            while (more-- && (*s & 0xc0) == 0x80) c = c << 6 | (*s++ & 0x3f);
            if (c > 0xffff) {
                c -= 0x10000;
                wide.push_back((wchar_t)(0xd800 | c >> 10));
                wide.push_back((wchar_t)(0xdc00 | (c & 0x3ff)));
            } else
                wide.push_back((wchar_t)c);
        }
        wide.push_back(0);
    }
    f = _wfopen(wide.data(), L"wb");
#else
    FILE* f = fopen(path, "wb");
#endif
    if (!f) {
        why = "Could not write the converted model.";
        return false;
    }
    uint32_t head[5] = {0x46546c67u, 2, (uint32_t)(12 + 8 + json.size() + 8 + bin.size()), (uint32_t)json.size(), 0x4e4f534au};
    uint32_t tail[2] = {(uint32_t)bin.size(), 0x004e4942u};
    bool ok = fwrite(head, 4, 5, f) == 5 && fwrite(json.data(), 1, json.size(), f) == json.size() && fwrite(tail, 4, 2, f) == 2 &&
              fwrite(bin.data(), 1, bin.size(), f) == bin.size();
    ok = fclose(f) == 0 && ok;
    if (!ok) why = "Could not write the converted model. Is the drive full?";
    return ok;
}

}  // namespace

// Reads an FBX or OBJ file and writes a plain GLB. Returns 0, or 1 with a message in `error`.
AM_API int am_convert_scene(const char* input, const char* output, char* error, size_t capacity) {
    std::string why;
    ufbx_load_opts opts = {};
    opts.target_axes = ufbx_axes_right_handed_y_up;
    opts.target_unit_meters = 1.0f;
    opts.space_conversion = UFBX_SPACE_CONVERSION_MODIFY_GEOMETRY;
    opts.geometry_transform_handling = UFBX_GEOMETRY_TRANSFORM_HANDLING_MODIFY_GEOMETRY;
    opts.generate_missing_normals = true;
    opts.normalize_normals = true;
    opts.load_external_files = true;
    opts.ignore_missing_external_files = true;
    opts.obj_search_mtl_by_filename = true;
    opts.ignore_animation = true;
    opts.clean_skin_weights = true;
    ufbx_error err;
    ufbx_scene* scene = ufbx_load_file(input, &opts, &err);
    if (!scene) {
        char b[512];
        ufbx_format_error(b, sizeof b, &err);
        why = b;
    } else {
        Converter c;
        c.scene = scene;
        c.run();
        if (!c.o.nmeshes)
            why = "This file has no visible surfaces.";
        else
            write_glb(output, c.o, why);
        ufbx_free_scene(scene);
    }
    if (why.empty()) return 0;
    if (error && capacity) {
        snprintf(error, capacity, "%s", why.c_str());
    }
    return 1;
}
