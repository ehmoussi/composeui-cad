#include "core/packed_rows.h"

#include <climits>
#include <cstddef>
#include <cstdint>
#include <string>

namespace composeui_cad
{

template <typename Bits> std::string pack_rows(const Rows<Bits> &rows)
{
  const std::size_t count = rows.numbers.size();
  std::string packed(count * sizeof(Bits), '\0');
  std::size_t place = 0;
  for (std::size_t column = 0; column < rows.width; ++column)
  {
    Bits last = 0;
    for (std::size_t at = column; at < count; at += rows.width, ++place)
    {
      const Bits bits = rows.numbers.at(at);
      const auto step = static_cast<Bits>(bits - last); // modulo 2^16 or 2^32
      last = bits;
      for (std::size_t byte = 0; byte < sizeof(Bits); ++byte)
      {
        packed.at((byte * count) + place) = static_cast<char>(step >> (CHAR_BIT * byte));
      }
    }
  }
  return packed;
}

template std::string pack_rows(const Rows<std::uint16_t> &rows);
template std::string pack_rows(const Rows<std::uint32_t> &rows);

} // namespace composeui_cad
