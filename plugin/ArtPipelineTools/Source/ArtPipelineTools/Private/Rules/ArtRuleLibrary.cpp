#include "Rules/ArtRuleLibrary.h"

#include "HAL/FileManager.h"
#include "Misc/FileHelper.h"
#include "Misc/Paths.h"
#include "Rules/ArtRuleJson.h"

namespace
{
FString FolderOf(const FString& RelPath)
{
    const FString Folder = FPaths::GetPath(RelPath);
    return Folder == TEXT(".") ? FString() : Folder;
}
}

void FArtRuleLibrary::Load(const FString& InRoot)
{
    Root = InRoot;
    FPaths::NormalizeDirectoryName(Root);
    Rules.Reset();
    Sets.Reset();
    Errors.Reset();
    if (!IFileManager::Get().DirectoryExists(*Root))
    {
        Errors.Add(FString::Printf(TEXT("rules root does not exist: %s"), *Root));
        return;
    }

    TArray<FString> Files;
    IFileManager::Get().FindFilesRecursive(Files, *Root, TEXT("*.json"), true, false);
    Files.Sort();
    for (const FString& File : Files)
    {
        FString RelPath = File;
        FPaths::MakePathRelativeTo(RelPath, *(Root + TEXT("/")));
        FString Text;
        if (!FFileHelper::LoadFileToString(Text, *File))
        {
            Errors.Add(FString::Printf(TEXT("%s: cannot read file"), *RelPath));
            continue;
        }
        FString ParseError;
        const TSharedPtr<FJsonObject> Payload = ArtRuleJson::ParseObject(Text, ParseError);
        if (!Payload.IsValid())
        {
            Errors.Add(FString::Printf(TEXT("%s: invalid JSON: %s"), *RelPath, *ParseError));
            continue;
        }
        const bool bIsSet = RelPath.StartsWith(FString(ArtRuleJson::SetsDir) + TEXT("/"));
        TArray<FString> Problems = bIsSet ? ArtRuleJson::ValidateRuleSet(Payload) : ArtRuleJson::ValidateRule(Payload);
        const FString Key = Payload->GetStringField(bIsSet ? TEXT("set_id") : TEXT("rule_id"));
        if (Problems.IsEmpty() && Key != FPaths::GetBaseFilename(RelPath))
        {
            Problems.Add(FString::Printf(TEXT("file name must be %s.json"), *Key));
        }
        if (Problems.IsEmpty())
        {
            const FString* Existing = bIsSet ? (Sets.Contains(Key) ? &Sets[Key].RelPath : nullptr)
                                             : (Rules.Contains(Key) ? &Rules[Key].RelPath : nullptr);
            if (Existing)
            {
                Problems.Add(FString::Printf(TEXT("duplicate id %s (also %s)"), *Key, **Existing));
            }
        }
        if (!Problems.IsEmpty())
        {
            for (const FString& Problem : Problems)
            {
                Errors.Add(FString::Printf(TEXT("%s: %s"), *RelPath, *Problem));
            }
            continue;
        }
        if (bIsSet)
        {
            Sets.Add(Key, FArtRuleSetEntry{RelPath, ArtRuleJson::RuleSetFromJson(Payload)});
        }
        else
        {
            FArtRuleEntry Entry{RelPath, ArtRuleJson::RuleFromJson(Payload)};
            Entry.Rule.Folder = FolderOf(RelPath);
            Rules.Add(Key, MoveTemp(Entry));
        }
    }

    for (const TPair<FString, FArtRuleEntry>& Pair : Rules)
    {
        for (const FString& Child : Pair.Value.Rule.Children)
        {
            if (!Rules.Contains(Child))
            {
                Errors.Add(FString::Printf(TEXT("%s: unknown child rule %s"), *Pair.Value.RelPath, *Child));
            }
            else if (Rules[Child].Rule.bComposite)
            {
                Errors.Add(FString::Printf(TEXT("%s: child %s is itself composite"), *Pair.Value.RelPath, *Child));
            }
        }
    }
    for (const TPair<FString, FArtRuleSetEntry>& Pair : Sets)
    {
        for (const FString& RuleId : Pair.Value.Set.IncludeRules)
        {
            if (!Rules.Contains(RuleId))
            {
                Errors.Add(FString::Printf(TEXT("%s: unknown rule %s"), *Pair.Value.RelPath, *RuleId));
            }
        }
    }
}

bool FArtRuleLibrary::IsValidFolder(const FString& Folder)
{
    if (Folder.IsEmpty())
    {
        return true;
    }
    TArray<FString> Parts;
    Folder.ParseIntoArray(Parts, TEXT("/"), false);
    for (const FString& Part : Parts)
    {
        if (Part.IsEmpty() || Part == TEXT(".") || Part == TEXT("..") || Part.Contains(TEXT("\\"))
            || Part.Contains(TEXT(":")) || !FPaths::ValidatePath(Part))
        {
            return false;
        }
    }
    return Parts[0] != ArtRuleJson::SetsDir;
}

bool FArtRuleLibrary::SaveRule(const FArtRule& Rule, const FString& OldRuleId, TArray<FString>& OutErrors)
{
    const TSharedRef<FJsonObject> Payload = ArtRuleJson::RuleToJson(Rule, &OutErrors);
    OutErrors.Append(ArtRuleJson::ValidateRule(Payload));
    if (!IsValidFolder(Rule.Folder))
    {
        OutErrors.Add(FString::Printf(TEXT("folder must be a relative path without .., \\ or _sets: %s"), *Rule.Folder));
    }
    if (Rule.RuleId != OldRuleId && Rules.Contains(Rule.RuleId))
    {
        OutErrors.Add(FString::Printf(TEXT("duplicate id %s (also %s)"), *Rule.RuleId, *Rules[Rule.RuleId].RelPath));
    }
    for (const FString& Child : Rule.bComposite ? Rule.Children : TArray<FString>())
    {
        if (!Rules.Contains(Child))
        {
            OutErrors.Add(FString::Printf(TEXT("unknown child rule %s"), *Child));
        }
        else if (Rules[Child].Rule.bComposite)
        {
            OutErrors.Add(FString::Printf(TEXT("child %s is itself composite"), *Child));
        }
    }
    if (!OutErrors.IsEmpty())
    {
        return false;
    }

    const FString RelPath = Rule.Folder.IsEmpty() ? Rule.RuleId + TEXT(".json")
                                                  : Rule.Folder + TEXT("/") + Rule.RuleId + TEXT(".json");
    const FString Target = FPaths::Combine(Root, RelPath);
    const FArtRuleEntry* Old = OldRuleId.IsEmpty() ? nullptr : Rules.Find(OldRuleId);
    const bool bSameFile = Old && Old->RelPath.Equals(RelPath, ESearchCase::IgnoreCase);
    if (!bSameFile && IFileManager::Get().FileExists(*Target))
    {
        OutErrors.Add(FString::Printf(TEXT("%s already exists"), *RelPath));
        return false;
    }
    IFileManager::Get().MakeDirectory(*FPaths::GetPath(Target), true);
    if (!FFileHelper::SaveStringToFile(ArtRuleJson::Serialize(Payload), *Target,
                                       FFileHelper::EEncodingOptions::ForceUTF8WithoutBOM))
    {
        OutErrors.Add(FString::Printf(TEXT("cannot write %s"), *RelPath));
        return false;
    }
    if (Old && !bSameFile && !IFileManager::Get().Delete(*FPaths::Combine(Root, Old->RelPath)))
    {
        OutErrors.Add(FString::Printf(TEXT("saved %s but could not remove the old file %s"), *RelPath, *Old->RelPath));
        return false;
    }
    return true;
}

bool FArtRuleLibrary::DeleteRule(const FString& RuleId, FString& OutError)
{
    const FArtRuleEntry* Entry = Rules.Find(RuleId);
    if (!Entry)
    {
        OutError = FString::Printf(TEXT("unknown rule %s"), *RuleId);
        return false;
    }
    if (!IFileManager::Get().Delete(*FPaths::Combine(Root, Entry->RelPath)))
    {
        OutError = FString::Printf(TEXT("cannot delete %s"), *Entry->RelPath);
        return false;
    }
    return true;
}

FString FArtRuleLibrary::MakeUniqueRuleId(const FString& Base) const
{
    FString Candidate = Base;
    for (int32 Suffix = 2; Rules.Contains(Candidate); ++Suffix)
    {
        Candidate = FString::Printf(TEXT("%s_%d"), *Base, Suffix);
    }
    return Candidate;
}

TArray<FString> FArtRuleLibrary::ExpandRuleSet(const FArtRuleSet& Set) const
{
    TSet<FString> Chosen;
    for (const TPair<FString, FArtRuleEntry>& Pair : Rules)
    {
        for (const FString& Group : Pair.Value.Rule.Groups)
        {
            if (Set.IncludeGroups.Contains(Group))
            {
                Chosen.Add(Pair.Key);
            }
        }
    }
    for (const FString& RuleId : Set.IncludeRules)
    {
        if (Rules.Contains(RuleId))
        {
            Chosen.Add(RuleId);
        }
    }
    for (const FString& RuleId : Set.ExcludeRules)
    {
        Chosen.Remove(RuleId);
    }
    TArray<FString> Result = Chosen.Array();
    Result.Sort();
    return Result;
}
