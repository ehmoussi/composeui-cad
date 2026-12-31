#pragma once

#include <algorithm>
#include <cstddef>
#include <cstdlib>
#include <optional>
#include <stdexcept>
#include <string>
#include <tuple>
#include <unordered_map>
#include <utility>
#include <vector>

namespace composeui_cad
{

// The place of a face in the file, which does not change after an operation. Two faces of one part
// can come from the same entity: `rank` then counts from 2. A face without an entity has 0 as its
// entity, and its rank among those of its part, from 1.
struct FaceOrigin
{
  // A number of `FileStructure::part_keys`
  int part;
  // The number that the STEP file writes after `#`
  int entity;
  int rank;

  friend bool operator<(const FaceOrigin &first, const FaceOrigin &second)
  {
    return std::tie(first.part, first.entity, first.rank) <
           std::tie(second.part, second.entity, second.rank);
  }
  friend bool operator==(const FaceOrigin &first, const FaceOrigin &second)
  {
    return std::tie(first.part, first.entity, first.rank) ==
           std::tie(second.part, second.entity, second.rank);
  }
};

// The place of an edge or a vertex in the file: a face that has it, and its rank in this face, from
// 1. OCCT gives no entity to many of them.
struct BoundaryOrigin
{
  FaceOrigin face;
  int rank;

  friend bool operator<(const BoundaryOrigin &first, const BoundaryOrigin &second)
  {
    return std::tie(first.face, first.rank) < std::tie(second.face, second.rank);
  }
  friend bool operator==(const BoundaryOrigin &first, const BoundaryOrigin &second)
  {
    return std::tie(first.face, first.rank) == std::tie(second.face, second.rank);
  }
};

// The face of an edge or a vertex that is in none, such as those of a wire
constexpr FaceOrigin NO_FACE{-1, 0, 0};

// One step of a key: `#12`, or `~3` without an entity. In `#12~2`, the entity is not enough: 2 is
// the rank among the items of this entity, or the place of a component in its assembly.
inline std::string make_key_step(int entity, int rank)
{
  std::string step = entity == 0 ? std::string() : "#" + std::to_string(entity);
  if (rank != 0)
  {
    step += "~" + std::to_string(rank);
  }
  return step;
}

// Texts without repetition, each with a number from 0
class KeyTable
{
public:
  // Add a key, or the same with a rank if it is already here. Return its number.
  int add(const std::string &key)
  {
    std::string text = key;
    while (_numbers.count(text) != 0)
    {
      // A file can repeat a key many times: do not try the same ranks again.
      int &rank = _last_ranks.try_emplace(key, 1).first->second;
      ++rank;
      text = key + make_key_step(0, rank);
    }
    const int number = static_cast<int>(_keys.size());
    _numbers.emplace(text, number);
    _keys.push_back(std::move(text));
    return number;
  }
  [[nodiscard]] const std::string &get(int number) const
  {
    return _keys.at(static_cast<std::size_t>(number));
  }
  [[nodiscard]] std::optional<int> find(const std::string &key) const
  {
    const auto found = _numbers.find(key);
    return found == _numbers.end() ? std::nullopt : std::optional(found->second);
  }

private:
  std::vector<std::string> _keys;
  std::unordered_map<std::string, int> _numbers;
  // The last rank of each key that is repeated
  std::unordered_map<std::string, int> _last_ranks;
};

// An assembly of the file. Its number is its place in `FileStructure::assemblies`.
struct Assembly
{
  std::optional<std::string> name;
  std::optional<int> parent;
  // Those directly in it, in increasing order
  std::vector<int> assemblies;
};

// What the file says about the places of its parts. An operation does not change it, so all the
// models that come from one file share it.
struct FileStructure
{
  // The parts of the file, by their number in it
  KeyTable part_keys;
  // An assembly comes before those that it contains.
  std::vector<Assembly> assemblies;
  // The key of each assembly, with the same numbers
  KeyTable assembly_keys;
  // The assemblies that no other one contains
  std::vector<int> top_assemblies;
};

inline std::string make_face_key(const FileStructure &file, const FaceOrigin &origin)
{
  return file.part_keys.get(origin.part) + "/" + make_key_step(origin.entity, origin.rank);
}

// Read a key that `make_face_key` made. Another text gives nothing.
inline std::optional<FaceOrigin> parse_face_key(const FileStructure &file, const std::string &key)
{
  const std::size_t end = key.rfind('/');
  if (end == std::string::npos)
  {
    return std::nullopt;
  }
  const std::optional<int> part = file.part_keys.find(key.substr(0, end));
  if (!part)
  {
    return std::nullopt;
  }
  FaceOrigin origin{*part, 0, 0};
  constexpr int decimal = 10;
  const auto read_number = [&](char mark) {
    const std::size_t start = key.find(mark, end);
    return start == std::string::npos
               ? 0
               : static_cast<int>(std::strtol(key.substr(start + 1).c_str(), nullptr, decimal));
  };
  origin.entity = read_number('#');
  origin.rank = read_number('~');
  // The text can have something else around the numbers.
  return make_face_key(file, origin) == key ? std::optional(origin) : std::nullopt;
}

// What a key has before the rank of an edge or a vertex. They differ, so that the key of one never
// finds the other.
constexpr char EDGE_MARK = 'e';
constexpr char VERTEX_MARK = 'v';

inline std::string make_boundary_key(const FileStructure &file, const BoundaryOrigin &origin,
                                     char mark)
{
  const std::string step = mark + std::to_string(origin.rank);
  return origin.face == NO_FACE ? step : make_face_key(file, origin.face) + "/" + step;
}

// Read a key that `make_boundary_key` made. Another text gives nothing.
inline std::optional<BoundaryOrigin> parse_boundary_key(const FileStructure &file,
                                                        const std::string &key, char mark)
{
  const std::size_t end = key.rfind('/');
  const std::size_t start = end == std::string::npos ? 0 : end + 1;
  if (start >= key.size() || key.at(start) != mark)
  {
    return std::nullopt;
  }
  const std::optional<FaceOrigin> face =
      end == std::string::npos ? NO_FACE : parse_face_key(file, key.substr(0, end));
  if (!face)
  {
    return std::nullopt;
  }
  constexpr int decimal = 10;
  const BoundaryOrigin origin{
      *face,
      static_cast<int>(std::strtol(key.substr(start + 1).c_str(), nullptr, decimal)),
  };
  return make_boundary_key(file, origin, mark) == key ? std::optional(origin) : std::nullopt;
}

// The values of the pairs that have this first member, in a sorted list
template <typename Key>
std::vector<int> find_values(const std::vector<std::pair<Key, int>> &pairs, const Key &key)
{
  std::vector<int> values;
  for (auto pair = std::lower_bound(
           pairs.begin(), pairs.end(), key,
           [](const std::pair<Key, int> &other, const Key &value) { return other.first < value; });
       pair != pairs.end() && pair->first == key; ++pair)
  {
    values.push_back(pair->second);
  }
  return values;
}

// The places in the file of the faces, edges, or vertices of a model, by their number from 0. One
// that several others became has several places. One that an operation created has none.
template <typename Origin> class OriginIndex
{
public:
  using Pairs = std::vector<std::pair<Origin, int>>;

  OriginIndex(int size, Pairs pairs)
      : _pairs(std::move(pairs)), _keys(static_cast<std::size_t>(size))
  {
    std::sort(_pairs.begin(), _pairs.end());
    // The smallest place gives the key: a face that comes from several has the key of the one whose
    // part is first in the file.
    for (auto pair = _pairs.rbegin(); pair != _pairs.rend(); ++pair)
    {
      _keys.at(static_cast<std::size_t>(pair->second)) = pair->first;
    }
  }
  // What gives the key of an item
  [[nodiscard]] const std::optional<Origin> &key(int number) const
  {
    return _keys.at(static_cast<std::size_t>(number));
  }
  // The items that come from this place, in increasing order
  [[nodiscard]] std::vector<int> find(const Origin &origin) const
  {
    return find_values(_pairs, origin);
  }
  // All the places of each item, which give the next model its keys
  [[nodiscard]] std::vector<std::vector<Origin>> list() const
  {
    std::vector<std::vector<Origin>> origins(_keys.size());
    for (const auto &[origin, number] : _pairs)
    {
      origins.at(static_cast<std::size_t>(number)).push_back(origin);
    }
    return origins;
  }

private:
  // Sorted, for the searches by key
  Pairs _pairs;
  std::vector<std::optional<Origin>> _keys;
};

using FaceOrigins = OriginIndex<FaceOrigin>;
using BoundaryOrigins = OriginIndex<BoundaryOrigin>;

// What gives the key of a face, which always comes from the file
inline const FaceOrigin &get_key_origin(const FaceOrigins &origins, int face)
{
  if (const std::optional<FaceOrigin> &origin = origins.key(face))
  {
    return *origin;
  }
  throw std::logic_error("A face of the model has no place in the file");
}

} // namespace composeui_cad
