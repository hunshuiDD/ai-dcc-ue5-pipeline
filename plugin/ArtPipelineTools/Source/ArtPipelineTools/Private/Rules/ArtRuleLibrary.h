#pragma once

#include "CoreMinimal.h"
#include "Rules/ArtRuleTypes.h"

struct FArtRuleEntry
{
    /** Path relative to the rules root, forward slashes. */
    FString RelPath;
    FArtRule Rule;
};

struct FArtRuleSetEntry
{
    FString RelPath;
    FArtRuleSet Set;
};

/**
 * A rules root on disk: <folder...>/<rule_id>.json and _sets/<set_id>.json.
 * Mirrors shared/ue_rules.py load_library: bad files are reported in Errors, never thrown.
 */
class FArtRuleLibrary
{
public:
    void Load(const FString& InRoot);

    const FString& GetRoot() const { return Root; }
    const TMap<FString, FArtRuleEntry>& GetRules() const { return Rules; }
    const TMap<FString, FArtRuleSetEntry>& GetSets() const { return Sets; }
    const TArray<FString>& GetErrors() const { return Errors; }

    /**
     * Validates and writes a rule. OldRuleId is the id it was loaded under (empty for a new rule);
     * a changed id or folder moves the file. Existing files of other rules are never overwritten.
     */
    bool SaveRule(const FArtRule& Rule, const FString& OldRuleId, TArray<FString>& OutErrors);
    bool DeleteRule(const FString& RuleId, FString& OutError);

    FString MakeUniqueRuleId(const FString& Base) const;
    /** Rule ids selected by a set, sorted (shared/ue_rules.py expand_rule_set). */
    TArray<FString> ExpandRuleSet(const FArtRuleSet& Set) const;

    static bool IsValidFolder(const FString& Folder);

private:
    FString Root;
    TMap<FString, FArtRuleEntry> Rules;
    TMap<FString, FArtRuleSetEntry> Sets;
    TArray<FString> Errors;
};
