#pragma once

#include <cstddef>

namespace composeui_cad
{

// The number of an item among those of its type, from 0. Each type of item has its own type of
// number, so the compiler refuses the number of an edge where a function needs the one of a face.
template <typename Kind> class Number
{
public:
  constexpr Number() = default;
  constexpr explicit Number(int value) : _value(value)
  {
  }
  // The number of the item at this index of a list of all of them
  [[nodiscard]] static constexpr Number at(std::size_t index)
  {
    return Number(static_cast<int>(index));
  }
  [[nodiscard]] constexpr int value() const
  {
    return _value;
  }
  // Its index in a list of all the items
  [[nodiscard]] constexpr std::size_t index() const
  {
    return static_cast<std::size_t>(_value);
  }
  constexpr Number &operator++()
  {
    ++_value;
    return *this;
  }
  friend constexpr bool operator==(Number first, Number second)
  {
    return first._value == second._value;
  }
  friend constexpr bool operator!=(Number first, Number second)
  {
    return first._value != second._value;
  }
  friend constexpr bool operator<(Number first, Number second)
  {
    return first._value < second._value;
  }

private:
  int _value = 0;
};

using PartNumber = Number<struct PartKind>;
using FaceNumber = Number<struct FaceKind>;
using EdgeNumber = Number<struct EdgeKind>;
using VertexNumber = Number<struct VertexKind>;
using AssemblyNumber = Number<struct AssemblyKind>;
// A part of the file: an operation gives other parts to the model, each from one or several of
// these
using FilePartNumber = Number<struct FilePartKind>;

} // namespace composeui_cad
