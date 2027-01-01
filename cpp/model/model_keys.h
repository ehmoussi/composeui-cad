#pragma once

#include "model/number.h"

#include <algorithm>
#include <cstddef>
#include <optional>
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
  FilePartNumber part;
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
  int rank = 0;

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
constexpr FaceOrigin NO_FACE{FilePartNumber(-1), 0, 0};

// One step of a key: `#12`, or `~3` without an entity. In `#12~2`, the entity is not enough: 2 is
// the rank among the items of this entity, or the place of a component in its assembly.
std::string make_key_step(int entity, int rank);

// The keys of the parts or of the assemblies of a file, by their number. They are all different.
template <typename ItemNumber> class KeyTable
{
public:
  // Add a key, or the same with a rank if it is already here. Return its number.
  ItemNumber add(const std::string &key)
  {
    std::string text = key;
    while (_numbers.count(text) != 0)
    {
      // A file can repeat a key many times: do not try the same ranks again.
      int &rank = _last_ranks.try_emplace(key, 1).first->second;
      ++rank;
      text = key + make_key_step(0, rank);
    }
    const auto number = ItemNumber::at(_keys.size());
    _numbers.emplace(text, number);
    _keys.push_back(std::move(text));
    return number;
  }
  [[nodiscard]] const std::string &get(ItemNumber number) const
  {
    return _keys.at(number.index());
  }
  [[nodiscard]] std::optional<ItemNumber> find(const std::string &key) const
  {
    const auto found = _numbers.find(key);
    return found == _numbers.end() ? std::nullopt : std::optional(found->second);
  }

private:
  std::vector<std::string> _keys;
  std::unordered_map<std::string, ItemNumber> _numbers;
  // The last rank of each key that is repeated
  std::unordered_map<std::string, int> _last_ranks;
};

// An assembly of the file. Its number is its place in `FileStructure::assemblies`.
struct Assembly
{
  std::optional<std::string> name;
  std::optional<AssemblyNumber> parent;
  // Those directly in it, in increasing order
  std::vector<AssemblyNumber> assemblies;
};

// What the file says about the places of its parts. An operation does not change it, so all the
// models that come from one file share it.
struct FileStructure
{
  // The parts of the file, by their number in it
  KeyTable<FilePartNumber> part_keys;
  // An assembly comes before those that it contains.
  std::vector<Assembly> assemblies;
  // The key of each assembly, with the same numbers
  KeyTable<AssemblyNumber> assembly_keys;
  // The assemblies that no other one contains
  std::vector<AssemblyNumber> top_assemblies;
};

inline std::string make_face_key(const FileStructure &file, const FaceOrigin &origin)
{
  return file.part_keys.get(origin.part) + "/" + make_key_step(origin.entity, origin.rank);
}

// Read a key that `make_face_key` made. Another text gives nothing.
std::optional<FaceOrigin> parse_face_key(const FileStructure &file, const std::string &key);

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
std::optional<BoundaryOrigin> parse_boundary_key(const FileStructure &file, const std::string &key,
                                                 char mark);

// A value that a search finds with its key. Several entries of a list can have the same key.
template <typename Key, typename Value> struct Entry
{
  Key key;
  Value value;

  friend bool operator<(const Entry &first, const Entry &second)
  {
    return std::tie(first.key, first.value) < std::tie(second.key, second.value);
  }
  friend bool operator==(const Entry &first, const Entry &second)
  {
    return std::tie(first.key, first.value) == std::tie(second.key, second.value);
  }
};

// The values of the entries that have this key, in a sorted list
template <typename Key, typename Value>
std::vector<Value> find_values(const std::vector<Entry<Key, Value>> &entries, const Key &key)
{
  std::vector<Value> values;
  for (auto entry = std::lower_bound(
           entries.begin(), entries.end(), key,
           [](const Entry<Key, Value> &other, const Key &wanted) { return other.key < wanted; });
       entry != entries.end() && entry->key == key; ++entry)
  {
    values.push_back(entry->value);
  }
  return values;
}

// The places in the file of the faces, edges, or vertices of a model, by their number from 0. One
// that several others became has several places. One that an operation created has none.
template <typename Origin, typename ItemNumber> class OriginIndex
{
public:
  using Entries = std::vector<Entry<Origin, ItemNumber>>;

  OriginIndex(int size, Entries entries)
      : _entries(std::move(entries)), _keys(static_cast<std::size_t>(size))
  {
    std::sort(_entries.begin(), _entries.end());
    // An operation can make one item again from the pieces of another one.
    _entries.erase(std::unique(_entries.begin(), _entries.end()), _entries.end());
    // The smallest place gives the key: a face that comes from several has the key of the one whose
    // part is first in the file.
    for (auto entry = _entries.rbegin(); entry != _entries.rend(); ++entry)
    {
      _keys.at(entry->value.index()) = entry->key;
    }
  }
  // What gives the key of an item
  [[nodiscard]] const std::optional<Origin> &key(ItemNumber number) const
  {
    return _keys.at(number.index());
  }
  // The items that come from this place, in increasing order
  [[nodiscard]] std::vector<ItemNumber> find(const Origin &origin) const
  {
    return find_values(_entries, origin);
  }
  // All the places of all the items, sorted, which give the next model its keys
  [[nodiscard]] const Entries &entries() const
  {
    return _entries;
  }

private:
  // Sorted, for the searches by key
  Entries _entries;
  std::vector<std::optional<Origin>> _keys;
};

using FaceOrigins = OriginIndex<FaceOrigin, FaceNumber>;

using EdgeOrigins = OriginIndex<BoundaryOrigin, EdgeNumber>;

using VertexOrigins = OriginIndex<BoundaryOrigin, VertexNumber>;

// What gives the key of a face, which always comes from the file
const FaceOrigin &get_key_origin(const FaceOrigins &origins, FaceNumber face);

} // namespace composeui_cad
