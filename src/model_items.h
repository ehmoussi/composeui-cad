#pragma once

#include "model.h"
#include "model_keys.h"
#include "part_faces.h"

#include <algorithm>
#include <cstddef>
#include <functional>
#include <optional>
#include <string>
#include <utility>
#include <vector>

#include <nanobind/nanobind.h>

namespace composeui_cad
{

inline std::size_t hash_number(const CadModel &model, std::size_t number)
{
  constexpr std::size_t factor = 1000003;
  return (std::hash<const CadModel *>()(&model) * factor) ^ number;
}

// A part, a face, or an assembly of a model, as Python sees it: the model and a number. Python
// creates one when a program asks for it, and the model does not know it. It keeps its model alive.
class ModelItem
{
public:
  // The number must be one of the model.
  ModelItem(nanobind::object owner, const CadModel &model, int index)
      : _owner(std::move(owner)), _model(&model), _index(index)
  {
  }
  // The Python object of the model
  [[nodiscard]] const nanobind::object &owner() const
  {
    return _owner;
  }
  [[nodiscard]] const CadModel &model() const
  {
    return *_model;
  }
  [[nodiscard]] int index() const
  {
    return _index;
  }
  [[nodiscard]] std::size_t hash() const
  {
    return hash_number(*_model, static_cast<std::size_t>(_index));
  }
  [[nodiscard]] bool is_same(const ModelItem &other) const
  {
    return _model == other._model && _index == other._index;
  }

private:
  nanobind::object _owner;
  const CadModel *_model;
  int _index;
};

class PartItem : public ModelItem
{
public:
  using ModelItem::ModelItem;
  [[nodiscard]] const Part &part() const
  {
    return model().parts().at(static_cast<std::size_t>(index()));
  }
};

class FaceItem : public ModelItem
{
public:
  using ModelItem::ModelItem;
  // The color that the viewer shows: the one of the first part that has the face
  [[nodiscard]] std::optional<FileColor> color() const
  {
    const std::optional<int> part = model().part_of_face(index());
    return part ? find_color(model().parts().at(static_cast<std::size_t>(*part)), index())
                : std::nullopt;
  }
};

class AssemblyItem : public ModelItem
{
public:
  using ModelItem::ModelItem;
  [[nodiscard]] const Assembly &assembly() const
  {
    return model().file()->assemblies.at(static_cast<std::size_t>(index()));
  }
  [[nodiscard]] const std::string &key() const
  {
    return model().file()->assembly_keys.get(index());
  }
};

// Parts, faces, or assemblies of a model. It creates each one only when a program reads it, so a
// model with many faces does not need as many Python objects.
template <typename Item> class ItemSequence
{
public:
  // All those of the model, whose numbers go from 0 to `size`
  ItemSequence(nanobind::object owner, const CadModel &model, std::size_t size)
      : _owner(std::move(owner)), _model(&model), _size(size)
  {
  }
  // Those that have these numbers, in increasing order. The model owns the numbers.
  ItemSequence(nanobind::object owner, const CadModel &model, const std::vector<int> &numbers)
      : _owner(std::move(owner)), _model(&model), _numbers(&numbers), _size(numbers.size())
  {
  }
  [[nodiscard]] std::size_t size() const
  {
    return _size;
  }
  // Python cannot change a model, so the same numbers of the same model stay equal.
  [[nodiscard]] bool is_same(const ItemSequence &other) const
  {
    if (_model != other._model || _size != other._size)
    {
      return false;
    }
    for (std::size_t place = 0; place < _size; ++place)
    {
      if (number(place) != other.number(place))
      {
        return false;
      }
    }
    return true;
  }
  [[nodiscard]] std::size_t hash() const
  {
    const std::size_t first = _size == 0 ? 0 : static_cast<std::size_t>(number(0));
    return hash_number(*_model, first) + _size;
  }
  [[nodiscard]] Item get(std::size_t place) const
  {
    return {_owner, *_model, number(place)};
  }
  [[nodiscard]] std::optional<std::size_t> find(const Item &item) const
  {
    if (&item.model() != _model)
    {
      return std::nullopt;
    }
    if (_numbers == nullptr)
    {
      return static_cast<std::size_t>(item.index());
    }
    const auto place = std::lower_bound(_numbers->begin(), _numbers->end(), item.index());
    if (place == _numbers->end() || *place != item.index())
    {
      return std::nullopt;
    }
    return static_cast<std::size_t>(place - _numbers->begin());
  }

private:
  [[nodiscard]] int number(std::size_t place) const
  {
    return _numbers == nullptr ? static_cast<int>(place) : _numbers->at(place);
  }

  nanobind::object _owner;
  const CadModel *_model;
  const std::vector<int> *_numbers = nullptr;
  std::size_t _size;
};

} // namespace composeui_cad
