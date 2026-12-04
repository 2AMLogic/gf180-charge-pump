// Seeded, translation-only MaxRects strip packing. Input dimensions are manufacturing-grid ticks.
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstdlib>
#include <fstream>
#include <iostream>
#include <limits>
#include <random>
#include <tuple>
#include <vector>

struct Rect {
    int x, y, w, h;
};
using Score = std::pair<long long, long long>;
struct Part {
    int w, h, halo, left, bottom, right, top;
};
struct Result {
    long long area = std::numeric_limits<long long>::max();
    std::vector<Rect> rects;
    int trial = -1;
};

bool contains(const Rect &a, const Rect &b) {
    return a.x <= b.x && a.y <= b.y && a.x + a.w >= b.x + b.w && a.y + a.h >= b.y + b.h;
}

void subtract(std::vector<Rect> &free, const Rect &piece) {
    std::vector<Rect> next, split;
    for (auto f : free) {
        const int r = f.x + f.w, t = f.y + f.h, pr = piece.x + piece.w, pt = piece.y + piece.h;
        if (pr <= f.x || pt <= f.y || piece.x >= r || piece.y >= t) {
            next.push_back(f);
            continue;
        }
        if (piece.x > f.x)
            split.push_back({f.x, f.y, piece.x - f.x, f.h});
        if (pr < r)
            split.push_back({pr, f.y, r - pr, f.h});
        if (piece.y > f.y)
            split.push_back({f.x, f.y, f.w, piece.y - f.y});
        if (pt < t)
            split.push_back({f.x, pt, f.w, t - pt});
    }
    // Uncut maximal rectangles cannot lie inside a new split. Only the new fragments need pruning.
    for (auto f : split) {
        if (std::any_of(next.begin(), next.end(), [&](Rect a) { return contains(a, f); }))
            continue;
        next.erase(std::remove_if(next.begin(), next.end(), [&](Rect a) { return contains(f, a); }),
                   next.end());
        next.push_back(f);
    }
    free.swap(next);
}

Result pack(const std::vector<Part> &parts, int width, int height, int rule, const std::vector<int> &order) {
    std::vector<Rect> free{{0, 0, width, height}};
    Result result;
    result.rects.resize(parts.size());
    int xmin = width, ymin = height, xmax = 0, ymax = 0;
    for (int id : order) {
        auto p = parts[id];
        int w = p.w + 2 * p.halo, h = p.h + 2 * p.halo;
        Score best{std::numeric_limits<long long>::max(), 0};
        Rect placed{};
        for (const auto &f : free) {
            int dx = f.w - w, dy = f.h - h;
            if (dx < 0 || dy < 0)
                continue;
            Score score;
            switch (rule) {
            case 0:
                score = {f.y + h, f.x};
                break; // bottom left
            case 1:
                score = {std::min(dx, dy), std::max(dx, dy)};
                break; // best short side
            case 2:
                score = {1LL * f.w * f.h - 1LL * w * h, std::min(dx, dy)};
                break; // best area
            default:
                score = {std::max(dx, dy), std::min(dx, dy)}; // best long side
            }
            if (score < best) {
                best = score;
                placed = {f.x, f.y, w, h};
            }
        }
        if (!placed.w)
            return result;
        subtract(free, placed);
        Rect device{placed.x + p.halo, placed.y + p.halo, p.w, p.h};
        result.rects[id] = device;
        xmin = std::min(xmin, device.x + p.left);
        ymin = std::min(ymin, device.y + p.bottom);
        xmax = std::max(xmax, device.x + p.right);
        ymax = std::max(ymax, device.y + p.top);
    }
    result.area = 1LL * (xmax - xmin) * (ymax - ymin);
    return result;
}

int main(int argc, char **argv) {
    if (argc != 6)
        return 2;
    std::ifstream input(argv[1]);
    std::vector<Part> parts;
    int w, h, halo, minwidth = 0, typical = 0;
    long long area = 0, largest_total = 0;
    std::vector<std::pair<int, long long>> width_weights;
    int left, bottom, right, top;
    while (input >> w >> h >> halo >> left >> bottom >> right >> top) {
        if (w <= 0 || h <= 0 || halo < 0)
            return 2;
        parts.push_back({w, h, halo, left, bottom, right, top});
        w += 2 * halo;
        h += 2 * halo;
        area += 1LL * w * h;
        minwidth = std::max(minwidth, w);
        auto it =
            std::find_if(width_weights.begin(), width_weights.end(), [&](auto e) { return e.first == w; });
        if (it == width_weights.end())
            width_weights.emplace_back(w, 1LL * w * h);
        else
            it->second += 1LL * w * h;
    }
    if (parts.empty())
        return 2;
    for (auto e : width_weights)
        if (e.second > largest_total) {
            largest_total = e.second;
            typical = e.first;
        }
    int trials = std::stoi(argv[2]), seed = std::stoi(argv[3]);
    int upper = std::max(minwidth + typical, static_cast<int>(1.65 * std::sqrt(area)));
    int limit = std::stoi(argv[5]);
    if (limit)
        upper = limit;
    if (upper < minwidth)
        return 3;
    std::mt19937 rng(seed);
    auto sample = [&](double a, double b) { return std::uniform_real_distribution<double>(a, b)(rng); };
    Result best;
    for (int trial = 0; trial < trials; ++trial) {
        int width = std::uniform_int_distribution<int>(minwidth, upper)(rng);
        if (trial % 3 != 2) {
            width = std::max(minwidth, width / typical * typical);
            if (trial % 3 == 1)
                width += std::uniform_int_distribution<int>(0, typical / 2)(rng);
        }
        width = std::min(width, upper);
        int height = static_cast<int>(std::ceil(area * sample(1.025, 1.22) / width));
        int ordering = trial % 6, rule = (trial / 6) % 4;
        std::vector<std::pair<double, int>> ranks;
        double noise = sample(0.001, 0.35);
        for (int i = 0; i < static_cast<int>(parts.size()); ++i) {
            auto p = parts[i];
            double x = p.w + 2 * p.halo, y = p.h + 2 * p.halo, priority = 0;
            switch (ordering) {
            case 0:
                priority = x * y;
                break;
            case 1:
                priority = std::max(x, y);
                break;
            case 2:
                priority = y;
                break;
            case 3:
                priority = x;
                break;
            case 4:
                priority = x + y;
                break;
            default:
                priority = std::min(x, y);
            }
            ranks.emplace_back(-priority * sample(1.0 - noise, 1.0 + noise), i);
        }
        std::sort(ranks.begin(), ranks.end());
        std::vector<int> order;
        for (auto e : ranks)
            order.push_back(e.second);
        auto candidate = pack(parts, width, height, rule, order);
        if (candidate.area < best.area) {
            candidate.trial = trial;
            best = std::move(candidate);
        }
    }
    if (best.trial < 0)
        return 3;
    std::ofstream out(argv[4]);
    out << best.trial << ' ' << best.area << '\n';
    for (auto r : best.rects)
        out << r.x << ' ' << r.y << '\n';
    return out ? 0 : 2;
}
