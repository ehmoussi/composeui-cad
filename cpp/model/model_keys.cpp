#include "model/model_keys.h"

#include "model/number.h"

#include <cstddef>
#include <cstdlib>
#include <optional>
#include <stdexcept>
#include <string>

namespace composeui_cad
{

std::string make_key_step(int entity, int rank)
{
  std::string step = entity == 0 ? std::string() : "#" + std::to_string(entity);
  if (rank != 0)
  {
    step += "~" + std::to_string(rank);
  }
  return step;
}

std::optional<FaceOrigin> parse_face_key(const FileStructure &file, const std::string &key)
{
  const std::size_t end = key.rfind('/');
  if (end == std::string::npos)
  {
    return std::nullopt;
  }
  const std::optional<FilePartNumber> part = file.part_keys.find(key.substr(0, end));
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

std::optional<BoundaryOrigin> parse_boundary_key(const FileStructure &file, const std::string &key,
                                                 char mark)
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

const FaceOrigin &get_key_origin(const FaceOrigins &origins, FaceNumber face)
{
  if (const std::optional<FaceOrigin> &origin = origins.key(face))
  {
    return *origin;
  }
  throw std::logic_error("A face of the model has no place in the file");
}

} // namespace composeui_cad
