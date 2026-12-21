#import <UIKit/UIKit.h>

int main(int argc, char *argv[]) {
    @autoreleasepool {
        // This runs before UIApplicationMain, even if Swift startup or scene creation fails.
        NSFileManager *fm = [NSFileManager defaultManager];
        NSURL *docs = [[fm URLsForDirectory:NSDocumentDirectory inDomains:NSUserDomainMask] firstObject];
        if (docs != nil) {
            [fm createDirectoryAtURL:docs withIntermediateDirectories:YES attributes:nil error:NULL];
            NSURL *log = [docs URLByAppendingPathComponent:@"AyGraam-startup.log"];
            NSURL *previous = [docs URLByAppendingPathComponent:@"AyGraam-startup-previous.log"];
            if ([fm fileExistsAtPath:log.path]) {
                [fm removeItemAtURL:previous error:NULL];
                [fm moveItemAtURL:log toURL:previous error:NULL];
            }
            NSString *build = [[NSBundle mainBundle] objectForInfoDictionaryKey:@"CFBundleVersion"];
            NSString *text = [NSString stringWithFormat:@"AyGraam build %@\n%.3f  M00 main entered, calling UIApplicationMain\n", build ?: @"unknown", [NSProcessInfo processInfo].systemUptime];
            [text writeToURL:log atomically:YES encoding:NSUTF8StringEncoding error:NULL];
        }
        NSLog(@"AyGraam startup: M00 main entered");
        return UIApplicationMain(argc, argv, @"Application", @"AppDelegate");
    }
}
