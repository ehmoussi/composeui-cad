#include "model/model_history.h"

#include "model/model_keys.h"
#include "model/number.h"

#include <algorithm>
#include <iterator>
#include <memory>
#include <stdexcept>
#include <type_traits>
#include <utility>
#include <vector>

namespace composeui_cad
{
namespace
{

constexpr const char *NOT_RELATED =
    "The item is from a model that is not related to this one: no operation made one from the "
    "other. If you read the file again, search for the key of the item";

template <typename Value> void sort_once(std::vector<Value> &values)
{
  std::sort(values.begin(), values.end());
  values.erase(std::unique(values.begin(), values.end()), values.end());
}

std::shared_ptr<const ModelLinks> join_links(const ModelLinks &first, const ModelLinks &second)
{
  return std::make_shared<const ModelLinks>(ModelLinks{
      first.parts.join(second.parts),
      first.faces.join(second.faces),
      first.edges.join(second.edges),
      first.vertices.join(second.vertices),
  });
}

// The links of the items that have this type of number
template <typename ItemNumber> const ItemLinks<ItemNumber> &get_links(const ModelLinks &links)
{
  if constexpr (std::is_same_v<ItemNumber, PartNumber>)
  {
    return links.parts;
  }
  else if constexpr (std::is_same_v<ItemNumber, FaceNumber>)
  {
    return links.faces;
  }
  else if constexpr (std::is_same_v<ItemNumber, EdgeNumber>)
  {
    return links.edges;
  }
  else
  {
    return links.vertices;
  }
}

// What a search finds for these items, in increasing order
template <typename ItemNumber, typename Search>
std::vector<ItemNumber> follow(const std::vector<ItemNumber> &numbers, const Search &search)
{
  std::vector<ItemNumber> result;
  for (const ItemNumber number : numbers)
  {
    const std::vector<ItemNumber> found = search(number);
    result.insert(result.end(), found.begin(), found.end());
  }
  sort_once(result);
  return result;
}

} // namespace

template <typename ItemNumber>
ItemLinks<ItemNumber>::ItemLinks(Entries entries) : _next(std::move(entries))
{
  sort_once(_next);
  _previous.reserve(_next.size());
  std::transform(_next.begin(), _next.end(), std::back_inserter(_previous), [](const auto &link) {
    return Entry<ItemNumber, ItemNumber>{link.value, link.key};
  });
  std::sort(_previous.begin(), _previous.end());
}

template <typename Key, typename ItemNumber>
std::vector<Entry<Key, ItemNumber>> follow_entries(
    const std::vector<Entry<Key, ItemNumber>> &entries, const ItemLinks<ItemNumber> &links)
{
  std::vector<Entry<Key, ItemNumber>> result;
  result.reserve(entries.size());
  for (const auto &[key, earlier] : entries)
  {
    for (const ItemNumber later : links.find_next(earlier))
    {
      result.push_back({key, later});
    }
  }
  return result;
}

template std::vector<Entry<FaceOrigin, FaceNumber>> follow_entries(
    const std::vector<Entry<FaceOrigin, FaceNumber>> &, const ItemLinks<FaceNumber> &);
template std::vector<Entry<BoundaryOrigin, EdgeNumber>> follow_entries(
    const std::vector<Entry<BoundaryOrigin, EdgeNumber>> &, const ItemLinks<EdgeNumber> &);
template std::vector<Entry<BoundaryOrigin, VertexNumber>> follow_entries(
    const std::vector<Entry<BoundaryOrigin, VertexNumber>> &, const ItemLinks<VertexNumber> &);

template <typename ItemNumber>
ItemLinks<ItemNumber> ItemLinks<ItemNumber>::join(const ItemLinks &next) const
{
  return ItemLinks(follow_entries(_next, next));
}

template class ItemLinks<PartNumber>;
template class ItemLinks<FaceNumber>;
template class ItemLinks<EdgeNumber>;
template class ItemLinks<VertexNumber>;

ModelHistory ModelHistory::add(std::shared_ptr<const ModelLinks> links) const
{
  ModelHistory result;
  for (const Step &step : _steps)
  {
    if (!step.model.expired())
    {
      result._steps.push_back(step);
    }
    else if (!result._steps.empty())
    {
      std::shared_ptr<const ModelLinks> &last = result._steps.back().links;
      last = join_links(*last, *step.links);
    }
  }
  result._steps.push_back({_mark, std::move(links)});
  return result;
}

std::vector<ModelHistory::Step>::const_iterator ModelHistory::find_step(
    const ModelHistory &earlier) const
{
  return std::find_if(_steps.begin(), _steps.end(),
                      [&](const Step &step) { return step.model.lock() == earlier._mark; });
}

template <typename ItemNumber>
std::vector<ItemNumber> ModelHistory::find(const ModelHistory &other, ItemNumber number) const
{
  const auto first = find_step(other);
  const auto last = other.find_step(*this);
  if (_mark != other._mark && first == _steps.end() && last == other._steps.end())
  {
    throw std::invalid_argument(NOT_RELATED);
  }
  // At most one of the two loops has steps.
  std::vector<ItemNumber> numbers = {number};
  for (auto step = first; step != _steps.end(); ++step)
  {
    const auto &links = get_links<ItemNumber>(*step->links);
    numbers = follow(numbers, [&](ItemNumber earlier) { return links.find_next(earlier); });
  }
  for (auto step = other._steps.rbegin(); step != std::make_reverse_iterator(last); ++step)
  {
    const auto &links = get_links<ItemNumber>(*step->links);
    numbers = follow(numbers, [&](ItemNumber later) { return links.find_previous(later); });
  }
  return numbers;
}

template std::vector<PartNumber> ModelHistory::find(const ModelHistory &, PartNumber) const;
template std::vector<FaceNumber> ModelHistory::find(const ModelHistory &, FaceNumber) const;
template std::vector<EdgeNumber> ModelHistory::find(const ModelHistory &, EdgeNumber) const;
template std::vector<VertexNumber> ModelHistory::find(const ModelHistory &, VertexNumber) const;

void check_related(const ModelHistory &first, const ModelHistory &second)
{
  if (!first.is_related(second))
  {
    throw std::invalid_argument(NOT_RELATED);
  }
}

} // namespace composeui_cad
