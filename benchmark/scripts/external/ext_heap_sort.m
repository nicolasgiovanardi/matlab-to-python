% External: TheAlgorithms/MATLAB-Octave, algorithms/sorting/heap_sort.m (MIT).
% Driver (ours). The function below is copied verbatim; it uses a NESTED function (siftDown),
% which checkpoint instrumentation does not support: expected to fall back to final-only.
list = [5 3 9 1 7 2 8 6 4 0 11 -3];
sorted = heapSort(list);
is_sorted = all(diff(sorted) >= 0);

function list = heapSort(list)
 
    function list = siftDown(list,root,theEnd) 
        while (root * 2) <= theEnd
 
            child = root * 2;
            if (child + 1 <= theEnd) && (list(child) < list(child+1))
                child = child + 1;
            end
 
            if list(root) < list(child)
                list([root child]) = list([child root]); %Swap
                root = child;
            else
                return
            end
 
        end %while
    end %siftDown
 
    count = numel(list);
 
    %Because heapify is called once in pseudo-code, it is inline here
    start = floor(count/2);
 
    while start >= 1
        list = siftDown(list, start, count);
        start = start - 1;
    end
    %End Heapify
 
    while count > 1
 
        list([count 1]) = list([1 count]); %Swap        
        count = count - 1;
        list = siftDown(list,1,count);
 
    end
 
end

