#pragma once

#include <cstddef>
#include <cstdint>
#include <string>
#include <vector>

namespace composeui_cad
{

// Rows of `width` numbers, one after the other, as the integers that have the same bits
template <typename Bits> struct Rows
{
  std::vector<Bits> numbers;
  std::size_t width;
};

// Writes the rows so that gzip makes them much smaller, without rounding any number. ComposeUI
// defines this form: its `pack_rows` writes the same bytes, and its `unpackRows` reads them in a
// browser. Each row becomes its difference with the one before: near points have near numbers, so
// most of its bytes are 0 or 255. The differences go column after column: the lowest byte of all of
// them, then the next byte of all, up to the highest.
template <typename Bits> std::string pack_rows(const Rows<Bits> &rows);

extern template std::string pack_rows(const Rows<std::uint16_t> &rows);
extern template std::string pack_rows(const Rows<std::uint32_t> &rows);

} // namespace composeui_cad
